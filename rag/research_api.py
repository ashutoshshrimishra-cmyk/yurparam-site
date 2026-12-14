#!/usr/bin/env python3
"""M2 Research API core: question → {answer, sources, classical_refs, findings, gaps}.

Retrieval-only. No model writes any field:

* ``sources``: modern cards that passed the arbiter for the audience; ``study_type`` comes
  from ``evidence.card_evidence`` (Europe PMC publication type), never from a model.
* ``classical_refs``: classical cards that passed the arbiter **and** whose reference
  passes ``citations.ClassicalCitationIndex.verify`` (a real verse number in the source).
* ``findings``: sentences copied verbatim from the shown abstracts/passages (result
  wording, see ``research_api_config.json``), each with its source number.
* ``gaps``: fixed sentences chosen by rules from the metadata (no RCT, abstract only,
  passages withheld by licence, …).
* ``answer``: one fixed-template sentence built from the above, or "" if nothing was found.

Licence lanes for classical sources are re-read from ``classical_sources.json`` at start-up,
so an index built when a source was ``cleared`` cannot show it after the lane changed.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import agents as ag
import evidence as ev
import concept_mapping as cm
import evidence_tiers as et
import gap_engine as ge
import study_extraction as se
from citations import ClassicalCitationIndex
from claim_check import split_claims

RAG_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = RAG_DIR / "research_api_config.json"
REGISTRY = RAG_DIR / "classical_sources.json"
API_SCHEMA = "anvesha-research-api/1.0"


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def current_lanes(path: Path = REGISTRY) -> dict[str, dict[str, Any]]:
    registry = json.loads(path.read_text(encoding="utf-8"))
    return {s["source_id"]: dict(s["licence_lane"]) for s in registry["sources"]}


class LaneOverrideIndex:
    """Wraps a UnifiedIndex; classical hits carry the licence lane from the current registry."""

    def __init__(self, inner: Any, lanes: Mapping[str, Mapping[str, Any]]) -> None:
        self.inner = inner
        self.lanes = dict(lanes)

    @property
    def embedder(self) -> Any:
        return getattr(self.inner, "embedder", None)

    def search(self, collection: str, query: str, top_k: int = 10) -> list[Any]:
        hits = self.inner.search(collection, query, top_k=top_k)
        if collection != "classical":
            return hits
        out = []
        for hit in hits:
            chunk = dict(hit.chunk)
            lane = self.lanes.get(str(chunk.get("source_id")))
            licence = dict(chunk.get("licence") or {})
            if lane is None:
                licence.update(status="blocked", redistribution_allowed=False, lane_note="source not in registry")
            else:
                licence.update(status=lane["status"], redistribution_allowed=bool(lane["redistribution_allowed"]))
            chunk["licence"] = licence
            out.append(replace(hit, chunk=chunk))
        return out


def citation_index_from_chunks(chunks: Iterable[Mapping[str, Any]]) -> ClassicalCitationIndex:
    passages = []
    for chunk in chunks:
        reference = chunk.get("reference") or {}
        if reference.get("internal_reference"):
            passages.append({**reference, "passage_id": chunk["chunk_id"]})
    return ClassicalCitationIndex(passages)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _cards(response: Mapping[str, Any], collection: str, use_expanded: bool) -> list[dict[str, Any]]:
    """Cards from the original query; expanded-query cards only if every expansion is approved.

    Proposed lexicon entries are "possibly related" (e.g. "Brahma" fuzzily matches the herb
    "Brahmi"); their hits must not be presented as sources for the question.
    """
    block = (response.get("results") or {}).get(collection) or {}
    groups = block.get("groups") or {}
    seen, out = set(), []
    for variant in ("original", "expanded") if use_expanded else ("original",):
        for card in groups.get(variant) or []:
            citation = card.get("citation") or {}
            keys = {card.get("record_id") or card.get("chunk_id")}
            title = re.sub(r"\W+", " ", str(citation.get("title") or "")).strip().casefold()
            if title and collection == "modern":
                keys.add(f"title:{title}")   # the same paper indexed from two Europe PMC sources
            if keys & seen:
                continue
            seen |= keys
            out.append(card)
    return out


def source_url(citation: Mapping[str, Any]) -> str | None:
    if citation.get("source_url"):
        return str(citation["source_url"])
    if citation.get("pmid"):
        return f"https://pubmed.ncbi.nlm.nih.gov/{citation['pmid']}/"
    if citation.get("doi"):
        return f"https://doi.org/{citation['doi']}"
    return None


def extract_finding(text: str, config: Mapping[str, Any]) -> str | None:
    rules = config["findings"]
    result = re.compile(rules["result_pattern"], re.IGNORECASE)
    skip = re.compile(rules["skip_pattern"], re.IGNORECASE)
    for sentence in split_claims(re.sub(r"\s+", " ", text or "")):
        clean = sentence.strip()
        if int(rules["min_chars"]) <= len(clean) <= int(rules["max_chars"]) and result.search(clean) and not skip.search(clean):
            return clean
    return None


def build_response(
    question: str,
    pipeline: Mapping[str, Any],
    citation_index: ClassicalCitationIndex,
    config: Mapping[str, Any] | None = None,
    index_info: Mapping[str, Any] | None = None,
    concept_mappings: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    config = config or load_config()
    index_info = dict(index_info or {})
    limits = config["limits"]
    expansions = pipeline.get("expansions") or []
    use_expanded = bool(expansions) and all(e.get("status") == "approved" for e in expansions)
    # Evidence tiers: cards that do not cover min_coverage of the question are not usable.
    modern_all = _cards(pipeline, "modern", use_expanded)
    classical_all = _cards(pipeline, "classical", use_expanded)
    modern_cards = et.usable(question, modern_all, config)
    classical_cards = et.usable(question, classical_all, config)
    tiers = et.tiers_for(question, {"modern": modern_cards, "classical": classical_cards}, config)
    sources: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    studies: list[dict[str, Any]] = []
    for card in modern_cards[: int(limits["max_sources"])]:
        citation = card.get("citation") or {}
        evidence = card.get("evidence") or ev.card_evidence(card)
        number = len(sources) + 1
        sources.append({
            "number": number,
            "title": citation.get("title") or card.get("title"),
            "journal": citation.get("journal"),
            "year": citation.get("year"),
            "study_type": evidence["study_type"],
            "study_type_basis": evidence.get("basis", {}).get("values"),
            "abstract_only": "abstract_only" in (evidence.get("flags") or []),
            "url": source_url(citation),
            "pmid": citation.get("pmid"),
            "doi": citation.get("doi"),
            "flags": card.get("flags", []),
            "coverage": card.get("coverage"),
        })
        studies.append({**se.extract_study(card), "number": number})
        sentence = extract_finding(card.get("text") or "", config)
        if sentence and len(findings) < int(limits["max_findings"]):
            findings.append({"text": sentence, "source": number, "kind": "verbatim_from_source"})

    classical_refs: list[dict[str, Any]] = []
    rejected_refs = 0
    for card in classical_cards:
        reference = card.get("reference") or {}
        check = citation_index.verify(str(reference.get("internal_reference") or ""))
        if not check.ok:
            rejected_refs += 1
            continue
        if len(classical_refs) < int(limits["max_classical_refs"]):
            classical_refs.append({
                "work": reference.get("work"),
                "reference": check.cite_as,
                "canonical_reference": check.canonical_reference,
                "text": card.get("text"),
                "edition": (reference.get("edition") or {}).get("title") if isinstance(reference.get("edition"), Mapping) else reference.get("edition_status"),
                "licence": (card.get("licence") or {}).get("license_id"),
                "attribution": (card.get("licence") or {}).get("attribution_statement"),
            })

    dropped = pipeline.get("dropped") or []
    withheld = sum(1 for d in dropped if d.get("collection") == "classical" and "licence" in str(d.get("reason")))
    gaps_text = config["gaps"]
    gaps: list[str] = []
    if pipeline.get("route") == "emergency":
        pass
    else:
        if not sources:
            gaps.append(gaps_text["no_modern"])
        else:
            strong = set(config["strong_study_types"])
            if not any(s["study_type"] in strong for s in sources):
                gaps.append(gaps_text["no_strong_design"])
            if all(s["abstract_only"] for s in sources):
                gaps.append(gaps_text["abstract_only"])
        if withheld:
            gaps.append(gaps_text["classical_withheld"].format(n=withheld))
        elif not classical_refs:
            gaps.append(gaps_text["no_classical"])
        if rejected_refs and not classical_refs:
            gaps.append(gaps_text["classical_unnumbered"].format(n=rejected_refs))
        if pipeline.get("partial"):
            gaps.append(gaps_text["partial"])
        if (modern_all or classical_all) and tiers["overall"] == "none":
            gaps.append(gaps_text["none_tier"])
        elif tiers["overall"] == "weak":
            gaps.append(gaps_text["weak_tier"])

    coverage = {
        "databases": index_info.get("databases") or ["Europe PMC (pilot index)", "SARIT / Saktumiva 2 classical index"],
        "query": question,
        "index_query": index_info.get("modern_query"),
        "date": index_info.get("built_at"),
        "number_screened": len(modern_all) + len(classical_all),
        "number_included": len(sources) + len(classical_refs),
        "classical_withheld": withheld,
    }
    matrix = ge.evidence_matrix(studies, classical_refs)
    gap_candidates = [] if pipeline.get("route") == "emergency" else ge.run_rules(question, matrix, coverage, tier_config=config)

    if sources or classical_refs:
        words = config["count_words"]
        count = lambda n, key: f"{n} {words[key][0 if n == 1 else 1]}"  # noqa: E731
        answer = config["answer_template"].format(studies=count(len(sources), "study"), passages=count(len(classical_refs), "passage"))
        if findings:
            answer += " " + config["answer_finding_template"].format(n=findings[0]["source"], text=findings[0]["text"])
    else:
        answer = ""
    return {
        "answer": answer,
        "sources": sources,
        "classical_refs": classical_refs,
        "findings": findings,
        "gaps": gaps,
        "gap_candidates": gap_candidates,
        # Reviewer-approved bridges only; proposals (lexicon, AyurParam) are never shown.
        "concept_bridges": [] if pipeline.get("route") == "emergency" else cm.bridges_for(question, concept_mappings, config),
        "evidence_matrix": matrix,
        "meta": {
            "schema": API_SCHEMA,
            "question": question,
            "route": pipeline.get("route"),
            "audience": pipeline.get("audience"),
            "mode": "retrieval_only",
            "generated_by": "rules and verbatim source text; no language model",
            "request_id": pipeline.get("request_id"),
            "partial": bool(pipeline.get("partial")),
            "expanded_results_used": use_expanded,
            "expansions": [
                {"term": e.get("expansion"), "status": e.get("status"), "source": e.get("source_name"),
                 "label": "approved" if e.get("status") == "approved" else "possibly_related (not used for sources)"}
                for e in expansions
            ],
            "classical_withheld_by_licence": withheld,
            "evidence_tier": tiers,
            "not_usable_low_coverage": {"modern": len(modern_all) - len(modern_cards), "classical": len(classical_all) - len(classical_cards)},
        },
    }


async def answer_question(
    question: str,
    *,
    index: Any,
    lexicon: Any,
    query_config: Mapping[str, Any],
    citation_index: ClassicalCitationIndex,
    audience: str = "public",
    config: Mapping[str, Any] | None = None,
    index_info: Mapping[str, Any] | None = None,
    concept_mappings: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Raises query_rules.QueryRejected for invalid input (the caller maps it to HTTP 400)."""
    import query_rules as qr

    pipeline = await ag.run_pipeline(question, lexicon=lexicon, index=index, config=query_config, audience=audience)
    if "error" in pipeline and "results" not in pipeline:
        raise qr.QueryRejected(str(pipeline["error"]), str(pipeline.get("message") or "invalid query"))
    return build_response(question, pipeline, citation_index, config, index_info, concept_mappings)


def empty_lexicon(query_config: Mapping[str, Any]) -> Any:
    import lexicon as lx

    return lx.Lexicon([], query_config["lexicon"])


def classical_chunks(index_dir: Path) -> Sequence[Mapping[str, Any]]:
    path = Path(index_dir) / "collections" / "classical" / "chunks.jsonl"
    return read_jsonl(path) if path.exists() else []
