#!/usr/bin/env python3
"""M2 Research API core: question → {answer, sources, classical_refs, findings, gaps}.

Retrieval-only unless a generator is switched on and the caller asks for it (``mode``, below).
In ``retrieval_only`` mode no model writes any field:

* ``sources``: modern cards that passed the arbiter for the audience; ``study_type`` comes
  from ``evidence.card_evidence`` (Europe PMC publication type), never from a model.
* ``classical_refs``: classical cards that passed the arbiter **and** whose reference
  passes ``citations.ClassicalCitationIndex.verify`` (a real verse number in the source).
* ``findings``: sentences copied verbatim from the shown abstracts/passages (result
  wording, see ``research_api_config.json``), each with its source number.
* ``gaps``: fixed sentences chosen by rules from the metadata (no RCT, abstract only,
  passages withheld by licence, …).
* ``answer``: one fixed-template sentence built from the above, or "" if nothing was found.

``mode`` is ``"retrieval_only"`` (everything above) or ``"grounded_answer"``: the generator wrote ``answer``
from the displayed modern sources only, and only sentences that ``claim_check.verify_claims`` kept stay
(``grounded_claims``, each with the source numbers it cites). ``retrieval_answer`` then holds the fixed
template line. Nothing found, an emergency route, no generator, a timeout, any error or no verified
sentence all give ``retrieval_only`` exactly as before; the model is not called when there are no sources.

Licence lanes for classical sources are re-read from ``classical_sources.json`` at start-up,
so an index built when a source was ``cleared`` cannot show it after the lane changed.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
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
from claim_check import verify_claims
from generator import summarise

RAG_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = RAG_DIR / "research_api_config.json"
REGISTRY = RAG_DIR / "classical_sources.json"
API_SCHEMA = "anvesha-research-api/1.0"


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def current_lanes(path: Path = REGISTRY) -> dict[str, dict[str, Any]]:
    registry = json.loads(path.read_text(encoding="utf-8"))
    return {s["source_id"]: dict(s["licence_lane"]) for s in registry["sources"]}


def source_links(path: Path = REGISTRY) -> dict[str, str]:
    """source_id → the page of the edition on GitHub (repository, ref and file from the registry); only https links."""
    registry = json.loads(path.read_text(encoding="utf-8"))
    links = {}
    for entry in registry["sources"]:
        if entry.get("repository") and entry.get("ref") and entry.get("file_path"):
            links[str(entry["source_id"])] = f"https://github.com/{entry['repository']}/blob/{entry['ref']}/{entry['file_path']}"
    return links


class LaneOverrideIndex:
    """Wraps a UnifiedIndex; classical hits carry the licence lane from the current registry."""

    def __init__(self, inner: Any, lanes: Mapping[str, Mapping[str, Any]]) -> None:
        self.inner = inner
        self.lanes = dict(lanes)

    @property
    def embedder(self) -> Any:
        return getattr(self.inner, "embedder", None)

    @property
    def reranker_status(self) -> str | None:
        return getattr(self.inner, "reranker_status", None)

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


def _cards(response: Mapping[str, Any], collection: str, use_expanded: bool,
           log: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Cards from the original query; expanded-query cards only if every expansion is approved.

    Proposed lexicon entries are "possibly related" (e.g. "Brahma" fuzzily matches the herb
    "Brahmi"); their hits must not be presented as sources for the question.
    """
    block = (response.get("results") or {}).get(collection) or {}
    groups = block.get("groups") or {}
    seen, out = set(), []
    for variant in ("original", "expanded"):
        for card in groups.get(variant) or []:
            entry = {"id": card.get("chunk_id"), "record_id": card.get("record_id"), "collection": collection, "variant": variant}
            if variant == "expanded" and not use_expanded:
                if log is not None and not any(e["id"] == entry["id"] for e in log):
                    log.append({**entry, "decision": "excluded", "reason": "expanded_query_not_approved"})
                continue
            citation = card.get("citation") or {}
            keys = {card.get("record_id") or card.get("chunk_id")}
            title = re.sub(r"\W+", " ", str(citation.get("title") or "")).strip().casefold()
            if title and collection == "modern":
                keys.add(f"title:{title}")   # the same paper indexed from two Europe PMC sources
            if keys & seen:
                if log is not None and not any(e["id"] == entry["id"] for e in log):
                    log.append({**entry, "decision": "excluded", "reason": "duplicate"})
                continue
            seen |= keys
            out.append(card)
    return out


def _paper_keys(card: Mapping[str, Any]) -> set[str]:
    keys = {str(card.get("record_id") or card.get("chunk_id"))}
    title = re.sub(r"\W+", " ", str((card.get("citation") or {}).get("title") or "")).strip().casefold()
    if title:
        keys.add(f"title:{title}")
    return keys


def _withheld_cards(response: Mapping[str, Any], use_expanded: bool, shown: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Modern cards the arbiter withheld for licence reasons, one per paper, minus papers already shown."""
    seen: set[str] = set()
    for card in shown:
        seen |= _paper_keys(card)
    out = []
    for card in response.get("licence_withheld") or []:
        if card.get("query_variant") == "expanded" and not use_expanded:
            continue
        keys = _paper_keys(card)
        if keys & seen:
            continue
        seen |= keys
        out.append(card)
    return out


def _modern_gap_keys(cards: Sequence[Mapping[str, Any]], strong: set[str]) -> set[str]:
    if not cards:
        return {"no_modern"}
    evidence = [card.get("evidence") or ev.card_evidence(card) for card in cards]
    keys = set()
    if not any(item["study_type"] in strong for item in evidence):
        keys.add("no_strong_design")
    if all("abstract_only" in (item.get("flags") or []) for item in evidence):
        keys.add("abstract_only")
    return keys


def _decide(log: list[dict[str, Any]], card: Mapping[str, Any], decision: str, reason: str) -> None:
    for entry in log:
        if entry["id"] == card.get("chunk_id") and entry.get("decision") is None:
            entry.update(decision=decision, reason=reason)
            return


def source_url(citation: Mapping[str, Any]) -> str | None:
    if citation.get("source_url"):
        return str(citation["source_url"])
    if citation.get("pmid"):
        return f"https://pubmed.ncbi.nlm.nih.gov/{citation['pmid']}/"
    if citation.get("doi"):
        return f"https://doi.org/{citation['doi']}"
    return None


STOPW = {"about","after","among","been","before","benefit","benefits","between","clinical",
         "does","during","effect","effects","evidence","have","into","patients","research",
         "review","role","studies","study","that","their","there","therapy","these","this",
         "treatment","trial","used","using","what","which","with"}


def _cwords(v):
    return set(re.findall(r"[a-z]{4,}", (v or "").casefold()))


def question_display_terms(question: str, expansions: Sequence[Mapping[str, Any]], generic: set[str]) -> set[str]:
    """Content words that may justify showing a record. Uncalibrated.

    Generic words such as "ayurveda" never count on their own. Only an approved
    expansion (or an approved spelling alias) adds a concept term. A candidate
    alias with approved/message_approved false adds nothing.
    """
    terms = _cwords(question) - STOPW - generic
    for item in expansions:
        if item.get("status") != "approved":
            continue
        terms |= (_cwords(str(item.get("expansion") or "")) | _cwords(str(item.get("query_term") or ""))) - STOPW - generic
    for row in load_spelling_candidates().get("aliases") or []:
        if row.get("approved") is not True or row.get("message_approved") is not True:
            continue
        if _cwords(str(row.get("term") or "")) & _cwords(question):
            terms |= _cwords(str(row.get("alias") or "")) - generic
    return terms


def load_spelling_candidates(path: Path | None = None) -> dict[str, Any]:
    file = path or Path(__file__).with_name("spelling_candidates.json")
    if not file.is_file():
        return {"approved": False, "message_approved": False, "aliases": []}
    return json.loads(file.read_text(encoding="utf-8"))


def passes_display_gate(card: Mapping[str, Any], terms: set[str]) -> bool:
    """Whole-word overlap only. A stray prefix inside another word does not count."""
    if not terms:
        return False
    citation = card.get("citation") or {}
    blob = " ".join(str(part or "") for part in (card.get("title"), card.get("text"), citation.get("title")))
    return bool(terms & _cwords(blob))


def extract_finding(text: str, config: Mapping[str, Any], question: str = "") -> str | None:
    """First verbatim result sentence that is about the question, not about another paper."""
    rules = config["findings"]
    result = re.compile(rules["result_pattern"], re.IGNORECASE)
    skip = re.compile(rules["skip_pattern"], re.IGNORECASE)
    terms = _cwords(question) - STOPW
    for sentence in split_claims(re.sub(r"\s+", " ", text or "")):
        clean = sentence.strip()
        if not int(rules["min_chars"]) <= len(clean) <= int(rules["max_chars"]):
            continue
        if not result.search(clean) or skip.search(clean):
            continue
        if re.search(r"[\[(]\s*\d+\s*[\])]", clean):
            continue
        if terms and not (terms & _cwords(clean)):
            continue
        return clean
    return None


def search_log(question: str, pipeline: Mapping[str, Any], screening: Sequence[Mapping[str, Any]],
               index_info: Mapping[str, Any]) -> dict[str, Any]:
    """What was searched, when, with which queries, and why each retrieved item was kept or not."""
    plan = pipeline.get("plan") or {}
    queries = plan.get("queries") or {}
    reasons: dict[str, int] = {}
    for entry in screening:
        if entry.get("decision") == "excluded":
            reasons[str(entry.get("reason"))] = reasons.get(str(entry.get("reason")), 0) + 1
    return {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "databases": [
            {"name": "Europe PMC", "collection": "modern", "access": "pilot index (local snapshot)",
             "index_query": index_info.get("modern_query"), "index_built_at": index_info.get("built_at")},
            {"name": "SARIT / Saktumiva 2 (TEI)", "collection": "classical", "access": "local index",
             "index_built_at": index_info.get("built_at")},
        ],
        "queries": [{"variant": name, "text": text} for name, text in queries.items() if text] or [{"variant": "original", "text": question}],
        "collections_searched": sorted((plan.get("quotas") or {}).keys()) or None,
        "screening": [dict(entry) for entry in screening],
        "counts": {
            "screened": len(screening),
            "included": sum(1 for e in screening if e.get("decision") == "included"),
            "excluded": sum(1 for e in screening if e.get("decision") == "excluded"),
            "excluded_by_reason": dict(sorted(reasons.items())),
        },
    }


def build_response(
    question: str,
    pipeline: Mapping[str, Any],
    citation_index: ClassicalCitationIndex,
    config: Mapping[str, Any] | None = None,
    index_info: Mapping[str, Any] | None = None,
    concept_mappings: Sequence[Mapping[str, Any]] = (),
    displayed_cards: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """``displayed_cards``, if given, is filled with the cards behind ``sources`` (same order, [n] = n-th card)."""
    config = config or load_config()
    index_info = dict(index_info or {})
    limits = config["limits"]
    expansions = pipeline.get("expansions") or []
    use_expanded = bool(expansions) and all(e.get("status") == "approved" for e in expansions)
    finding_query = " ".join([question] + [str(e.get("expansion") or "") for e in expansions if e.get("status") == "approved"])
    # Evidence tiers: cards that do not cover min_coverage of the question are not usable.
    screening: list[dict[str, Any]] = [
        {"id": d.get("chunk_id"), "record_id": d.get("record_id"), "collection": d.get("collection"),
         "variant": d.get("variant"), "decision": "excluded", "reason": str(d.get("reason"))}
        for d in pipeline.get("dropped") or []
    ]
    modern_all = _cards(pipeline, "modern", use_expanded, screening)
    classical_all = _cards(pipeline, "classical", use_expanded, screening)
    for card in modern_all + classical_all:
        screening.append({"id": card.get("chunk_id"), "record_id": card.get("record_id"), "collection": card.get("collection"),
                          "variant": card.get("query_variant"), "decision": None, "reason": None})
    modern_cards = et.usable(question, modern_all, config)
    classical_cards = et.usable(question, classical_all, config)
    usable_ids = {c.get("chunk_id") for c in modern_cards + classical_cards}
    for card in modern_all + classical_all:
        if card.get("chunk_id") not in usable_ids:
            _decide(screening, card, "excluded", "coverage_below_minimum")
    # Records hidden from this audience by licence still count for tiers and gap checks.
    hidden_all = _withheld_cards(pipeline, use_expanded, modern_all)
    hidden_cards = et.usable(question, hidden_all, config)
    gate_cfg = config.get("display_gate") or {}
    generic = {w.casefold() for w in gate_cfg.get("generic_words") or ["ayurveda", "ayurvedic"]}
    display_terms = question_display_terms(question, expansions, generic)

    def apply_gate(cards: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        kept, blocked = [], []
        for card in cards:
            (kept if passes_display_gate(card, display_terms) else blocked).append(card)
        return kept, blocked

    modern_cards, modern_blocked = apply_gate(modern_cards)
    classical_cards, classical_blocked = apply_gate(classical_cards)
    hidden_cards, _hidden_blocked = apply_gate(hidden_cards)
    for card in modern_blocked + classical_blocked:
        _decide(screening, card, "excluded", "below_display_gate")
    gate_hid_all = bool(modern_blocked or classical_blocked) and not modern_cards and not classical_cards
    tiers = et.tiers_for(question, {"modern": modern_cards + hidden_cards, "classical": classical_cards}, config)
    sources: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    studies: list[dict[str, Any]] = []
    for card in modern_cards[int(limits["max_sources"]):]:
        _decide(screening, card, "excluded", "over_display_limit")
    for card in modern_cards[: int(limits["max_sources"])]:
        _decide(screening, card, "included", "shown_as_source")
        citation = card.get("citation") or {}
        evidence = card.get("evidence") or ev.card_evidence(card)
        skip_finding = evidence["study_type"] in {"correction_notice", "trial_protocol", "commentary"}
        number = len(sources) + 1
        evidence_flags = list(evidence.get("flags") or [])
        sources.append({
            "number": number,
            "title": citation.get("title") or card.get("title"),
            "journal": citation.get("journal"),
            "year": citation.get("year"),
            "authors": citation.get("authors"),
            "study_type": evidence["study_type"],
            "study_type_basis": evidence.get("basis", {}).get("values"),
            "abstract_only": "abstract_only" in evidence_flags,
            "retracted": "retracted_per_metadata" in evidence_flags,
            "preprint": "preprint_not_peer_reviewed" in evidence_flags,
            "url": source_url(citation),
            "pmid": citation.get("pmid"),
            "doi": citation.get("doi"),
            "flags": card.get("flags", []),
            "coverage": card.get("coverage"),
        })
        studies.append({**se.extract_study(card), "number": number})
        sentence = None if skip_finding else extract_finding(card.get("text") or "", config, finding_query)
        if sentence and len(findings) < int(limits["max_findings"]):
            findings.append({"text": sentence, "source": number, "kind": "verbatim_from_source"})

    classical_refs: list[dict[str, Any]] = []
    rejected_refs = 0
    for card in classical_cards:
        reference = card.get("reference") or {}
        check = citation_index.verify(str(reference.get("internal_reference") or ""))
        if not check.ok:
            rejected_refs += 1
            _decide(screening, card, "excluded", f"citation_check:{check.reason}")
            continue
        if len(classical_refs) >= int(limits["max_classical_refs"]):
            _decide(screening, card, "excluded", "over_display_limit")
        else:
            _decide(screening, card, "included", "verified_classical_reference")
            classical_refs.append({
                "url": _classical_links().get(str(card.get("source_id"))),
                "work": reference.get("work"),
                "reference": check.cite_as,
                "canonical_reference": check.canonical_reference,
                "text": card.get("text"),
                "edition": (reference.get("edition") or {}).get("title") if isinstance(reference.get("edition"), Mapping) else reference.get("edition_status"),
                "licence": (card.get("licence") or {}).get("license_id"),
                "attribution": (card.get("licence") or {}).get("attribution_statement"),
            })

    dropped = pipeline.get("dropped") or []
    withheld = len({d.get("chunk_id") for d in dropped if d.get("collection") == "classical" and "licence" in str(d.get("reason"))})
    gaps_text = config["gaps"]
    gaps: list[str] = []
    displayed = modern_cards[: int(limits["max_sources"])]
    if displayed_cards is not None:
        displayed_cards.extend(displayed)
    undisplayed = modern_cards[int(limits["max_sources"]):] + hidden_cards
    all_modern = displayed + undisplayed
    not_displayed = len(undisplayed)
    if pipeline.get("route") == "emergency":
        pass
    elif gate_hid_all:
        gaps.append(gaps_text["below_display_gate"])
    else:
        strong = set(config["strong_study_types"])
        on_all = _modern_gap_keys(all_modern, strong)
        on_shown = _modern_gap_keys(displayed, strong)
        for key in ("no_strong_design", "abstract_only"):
            if key in on_all:
                gaps.append(gaps_text[key])
            elif key in on_shown:   # true for the displayed records only: say so
                gaps.append(gaps_text["not_displayed"][key].format(n=len(displayed), m=not_displayed))
        if "no_modern" in on_all and (modern_all or hidden_all):
            gaps.append(gaps_text["filtered_coverage"])
        elif "no_modern" in on_all:
            gaps.append(gaps_text["no_modern"])
        elif "no_modern" in on_shown:
            gaps.append(gaps_text["not_displayed"]["no_modern"].format(n=len(displayed), m=not_displayed))
        if withheld:
            gaps.append(gaps_text["classical_withheld"].format(n=withheld))
        elif not classical_refs:
            gaps.append(gaps_text["no_classical"])
        if rejected_refs and not classical_refs:
            gaps.append(gaps_text["classical_unnumbered"].format(n=rejected_refs))
        if pipeline.get("partial"):
            gaps.append(gaps_text["partial"])
        if (modern_all or classical_all or hidden_all) and tiers["overall"] == "none":
            gaps.append(gaps_text["none_tier"])
        elif tiers["overall"] == "weak":
            gaps.append(gaps_text["weak_tier"])

    coverage = {
        "databases": index_info.get("databases") or ["Europe PMC (pilot index)", "SARIT / Saktumiva 2 classical index"],
        "query": question,
        "index_query": index_info.get("modern_query"),
        "date": index_info.get("built_at"),
        "number_screened": len(screening),
        "number_included": len(sources) + len(classical_refs),
        "classical_withheld": withheld,
        "number_not_displayed": not_displayed,
    }
    matrix = ge.evidence_matrix(studies, classical_refs)   # displayed rows only; this one is returned
    gap_candidates: list[dict[str, Any]] = []
    suppressed: list[str] = []
    if pipeline.get("route") != "emergency":
        # Rules run on every retrieved record; records not displayed get ids N1, N2, … (never listed).
        hidden_studies = [{**se.extract_study(card), "evidence_id": f"N{i}"} for i, card in enumerate(undisplayed, start=1)]
        full_matrix = ge.evidence_matrix(studies + hidden_studies, classical_refs)
        gap_candidates = ge.run_rules(question, full_matrix, coverage, tier_config=config)
        if not_displayed:
            shown_only = {item["rule_id"] for item in ge.run_rules(question, matrix, coverage, tier_config=config)}
            fired = {item["rule_id"] for item in gap_candidates}
            suppressed = sorted(shown_only - fired)
            note = gaps_text["gap_candidate_basis"].format(n=len(displayed), m=not_displayed)
            for item in gap_candidates:
                if item["rule_id"] not in shown_only or any(e.startswith("N") for e in item["evidence_ids"]):
                    item["basis_note"] = note

    review_cfg = config.get("public_review_metadata") or {}
    withheld_records = None
    if hidden_cards and review_cfg.get("enabled"):
        fields = list(review_cfg["fields"])
        listed = hidden_cards[: int(review_cfg["max_records"])]
        records = []
        for card in listed:
            citation = card.get("citation") or {}
            values = {"title": citation.get("title") or card.get("title"), "journal": citation.get("journal"),
                      "year": citation.get("year"), "pmid": citation.get("pmid"), "doi": citation.get("doi"),
                      "url": source_url(citation)}
            records.append({key: values.get(key) for key in fields})   # never the abstract text
        withheld_records = {"count": len(hidden_cards), "label": review_cfg["label"].format(n=len(hidden_cards)),
                            "fields": fields, "records": records}
        listed_ids = {card.get("chunk_id") for card in listed}
        for entry in screening:
            if entry["id"] in listed_ids:
                entry["reason"] = f"{entry['reason']}; metadata only listed (title, journal, year, link)"

    if sources or classical_refs:
        words = config["count_words"]
        count = lambda n, key: f"{n} {words[key][0 if n == 1 else 1]}"  # noqa: E731
        answer = config["answer_template"].format(studies=count(len(sources), "study"), passages=count(len(classical_refs), "passage"))
        if findings:
            answer += " " + config["answer_finding_template"].format(n=findings[0]["source"], text=findings[0]["text"])
    else:
        answer = ""
    if pipeline.get("route") == "emergency":
        answer = str(config.get("emergency_interim") or "")
        sources, classical_refs, findings = [], [], []
    if withheld_records and pipeline.get("route") != "emergency":
        answer = f"{answer} {review_cfg['answer_text'].format(label=withheld_records['label'])}".strip()
    return {
        "mode": "retrieval_only",
        "answer": answer,
        "sources": sources,
        "classical_refs": classical_refs,
        "findings": findings,
        "gaps": gaps,
        "gap_candidates": gap_candidates,
        # Reviewer-approved bridges only; proposals (lexicon, AyurParam) are never shown.
        "concept_bridges": [] if pipeline.get("route") == "emergency" else cm.with_confidence(
            cm.bridges_for(question, concept_mappings, config), displayed, classical_refs, config),
        "withheld_records": None if pipeline.get("route") == "emergency" else withheld_records,
        "emergency": pipeline.get("emergency") if pipeline.get("route") == "emergency" else None,
        "evidence_matrix": matrix,
        "meta": {
            "schema": API_SCHEMA,
            "question": question,
            "route": pipeline.get("route"),
            "audience": pipeline.get("audience"),
            "mode": "retrieval_only",
            "generated_by": "rules and verbatim source text; no language model",
            "generation": {"requested": False, "outcome": "not_requested"},
            "request_id": pipeline.get("request_id"),
            "partial": bool(pipeline.get("partial")),
            "expanded_results_used": use_expanded,
            "expansions": [
                {"term": e.get("expansion"), "status": e.get("status"), "source": e.get("source_name"),
                 "label": "approved" if e.get("status") == "approved" else "possibly_related (not used for sources)"}
                for e in expansions
            ],
            "classical_withheld_by_licence": withheld,
            "modern_withheld_by_licence": len(hidden_cards),
            "modern_not_displayed": not_displayed,
            "gap_rules_not_true_for_all_records": suppressed,
            "evidence_tier": tiers,
            "search_log": search_log(question, pipeline, screening, index_info),
            "not_usable_low_coverage": {"modern": len(modern_all) - len(modern_cards), "classical": len(classical_all) - len(classical_cards)},
        },
    }


_CLASSICAL_LINKS: dict[str, str] = {}


def _classical_links() -> dict[str, str]:
    if not _CLASSICAL_LINKS:
        try:
            _CLASSICAL_LINKS.update(source_links())
        except (OSError, ValueError, KeyError):
            _CLASSICAL_LINKS["_unavailable"] = ""   # no links, but never an error in the response
    return _CLASSICAL_LINKS


def _label(language: str | None) -> str:
    """Fixed wording above a grounded answer, English or Hindi (Devanagari); Hinglish questions get English."""
    name = "hi" if language == "hi" else "en"
    return str(json.loads((RAG_DIR / "i18n" / f"{name}.json").read_text(encoding="utf-8"))["answer.grounded_label"])


def _clean_sentence(text: str) -> str:
    """A claim split at ';' ends with the semicolon; show it as a sentence."""
    value = text.strip()
    return value[:-1].rstrip() + "." if value.endswith(";") else value


def _fallback(response: dict[str, Any], outcome: str, **detail: Any) -> dict[str, Any]:
    response["mode"] = "retrieval_only"
    response["meta"]["generation"] = {"requested": True, "outcome": outcome, **detail}
    return response


async def add_grounded_answer(
    question: str,
    response: dict[str, Any],
    cards: Sequence[Mapping[str, Any]],
    *,
    generator: Any | None,
    generator_config: Mapping[str, Any] | None,
    claim_language: str | None = None,
    semantic_support: Any | None = None,
) -> dict[str, Any]:
    """Let the generator write ``answer`` from the displayed sources only; keep it only if sentences survive the check.

    Never raises and never makes the response worse than retrieval-only: any problem returns the response
    exactly as ``build_response`` made it, with ``mode`` ``retrieval_only`` and the outcome in ``meta.generation``.
    """
    try:
        if generator is None or generator_config is None:
            return _fallback(response, "generator_disabled")
        if (response.get("meta") or {}).get("route") == "emergency":
            return _fallback(response, "emergency_route")
        if not cards:
            return _fallback(response, "no_sources")   # nothing retrieved: the model is not called
        prepared = [{**card, "evidence": card.get("evidence") or ev.card_evidence(card)} for card in cards]
        budget = float(generator_config["generation"]["timeout_ms"]) / 1000 + 5
        summary = await asyncio.wait_for(
            summarise(question, prepared, generator, generator_config, claim_language=claim_language, semantic_support=semantic_support),
            budget,
        )
        if not summary.get("enabled"):
            return _fallback(response, "generator_disabled")
        claims = summary.get("claims") or []
        if summary.get("mode") != "summary" or not claims:
            reasons = sorted({str(item.get("reason")) for item in summary.get("dropped") or []})
            outcome = "nothing_verified" if summary.get("dropped") else "model_failed"
            return _fallback(response, outcome, detail=str(summary.get("reason") or ""), dropped_reasons=reasons)
        if all(item.get("support_method") == "abstain" for item in claims):
            return _fallback(response, "model_abstained")   # "not enough evidence": keep the retrieval output, it lists what was found
        grounded = [{"text": _clean_sentence(item["text"]), "sources": list(item.get("cited") or [])} for item in claims]
        response["retrieval_answer"] = response["answer"]
        response["answer"] = " ".join(item["text"] for item in grounded)
        response["answer_label"] = _label(claim_language)
        response["grounded_claims"] = grounded
        response["mode"] = "grounded_answer"
        response["meta"]["mode"] = "grounded_answer"
        response["meta"]["generated_by"] = ("AyurParam model, from the displayed sources only; each sentence kept only after "
                                            "claim_check.verify_claims (deterministic, lexical, thresholds uncalibrated)")
        response["meta"]["generation"] = {
            "requested": True, "outcome": "grounded", "sentences_kept": len(grounded), "sentences_dropped": len(summary.get("dropped") or []),
            "dropped_reasons": sorted({str(item.get("reason")) for item in summary.get("dropped") or []}),
            "generator": summary.get("generator"), "verifier": summary.get("verifier"),
        }
        return response
    except asyncio.TimeoutError:
        return _fallback(response, "model_failed", detail="timeout")
    except Exception as error:  # noqa: BLE001 - the site must never break because of the model
        return _fallback(response, "model_failed", detail=type(error).__name__)


def verify_semantic_hook(index: Any, config: Mapping[str, Any] | None = None) -> Any | None:
    """The embedder-backed support function for ``/verify``, or None while ``claim_check.semantic_in_verify_endpoint`` is off."""
    rules = (config or ev.load_evidence_config())["claim_check"]
    return ag.semantic_support_from(index) if rules.get("semantic_in_verify_endpoint") else None


def verify_nli_hook(model: Any, config: Mapping[str, Any] | None = None) -> Any | None:
    """The NLI function for ``/verify`` (one per request, its time budget starts now), or None while ``claim_check.nli_mode`` is "off".

    With the mode on and no model loaded the hook still exists and answers "skipped", so the sentence is dropped
    (``nli_not_run``) instead of being checked by a weaker rule than the one that was switched on.
    """
    rules = (config or ev.load_evidence_config())["claim_check"]
    if rules.get("nli_mode", "off") == "off":
        return None
    import nli_support

    return nli_support.entailment_hook(model, max_seconds=float((rules.get("nli") or {}).get("max_seconds_per_request", 5.0)))


def verify_answer(
    answer: str,
    sources: Sequence[Mapping[str, Any]],
    *,
    language: str | None = None,
    semantic_support: Any | None = None,
    config: Mapping[str, Any] | None = None,
    entailment: Any | None = None,
) -> dict[str, Any]:
    """Check a model-written answer against the numbered passages it was written from; no model, no network.

    ``sources``: ``{number, text, title?, study_type?, pmid?, doi?}``. Returns the sentences that survive
    ``claim_check.verify_claims`` (each with the numbers it cites) and why the others were dropped. The caller
    shows only the kept sentences. Without ``semantic_support`` a sentence about a passage in another language
    than the claim (an English sentence about a Sanskrit verse) cannot be matched word by word and is dropped
    unless it quotes the verse.

    ``details`` has one row per sentence, in order: decision (kept / dropped / abstain), the drop reason, the
    support number that decided it, its method, and the lexical and semantic scores (``scores``). Meant for
    logs and tuning, not for display. The numbers are uncalibrated scores, not probabilities. ``settings``
    says which rules produced them.
    """
    cards = [
        {"number": int(item["number"]), "chunk_id": f"v{int(item['number'])}", "title": item.get("title"),
         "text": f"{item.get('title') or ''}. {item.get('text') or ''}".strip(". "),
         "body": str(item.get("text") or ""),
         "citation": {"pmid": item.get("pmid"), "doi": item.get("doi")},
         "evidence": {"study_type": item.get("study_type") or "design_not_stated"}}
        for item in sources
    ]
    verified = verify_claims(answer, cards, config=config, claim_language=language, semantic_support=semantic_support, entailment=entailment)
    kept = [item for item in verified["claims"] if item.get("support_method") != "abstain"]   # "not enough evidence" is not an answer
    claims = [{"text": _clean_sentence(item["text"]), "sources": list(item.get("cited") or [])} for item in kept]
    rows = [{"decision": "abstain" if item.get("support_method") == "abstain" else "kept", **item} for item in verified["claims"]]
    rows += [{"decision": "dropped", **item} for item in verified["dropped"]]
    details = [{
        "position": item.get("position"), "text": item["text"], "cited": list(item.get("cited") or []),
        "decision": item["decision"], "reason": item.get("reason"), "support": item.get("support"),
        "method": item.get("support_method"), "scores": item.get("scores"),
    } for item in sorted(rows, key=lambda row: row.get("position", 0))]
    rules = (config or ev.load_evidence_config())["claim_check"]
    return {
        "claims": claims,
        "answer": " ".join(item["text"] for item in claims),
        "answer_label": _label(language) if claims else None,
        "dropped": len(verified["dropped"]),
        "dropped_reasons": sorted({str(item.get("reason")) for item in verified["dropped"]}),
        "verifier": verified.get("verifier"),
        "details": details,
        "settings": {
            "support_basis": rules.get("support_basis", "cited_text"), "semantic_backstop": bool(rules.get("semantic_backstop", False)),
            "semantic_available": semantic_support is not None, "nli_mode": rules.get("nli_mode", "off") if entailment is not None else "off",
            "min_support": rules["min_support"],
            "semantic_min_support": rules["semantic_min_support"], "scores_are": "uncalibrated",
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
    generate: bool = False,
    generator: Any | None = None,
    generator_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Raises query_rules.QueryRejected for invalid input (the caller maps it to HTTP 400).

    ``generate`` is the caller's request for a grounded answer; without it, or without a working
    generator, the result is the retrieval-only response.
    """
    import query_rules as qr

    pipeline = await ag.run_pipeline(question, lexicon=lexicon, index=index, config=query_config, audience=audience)
    if "error" in pipeline and "results" not in pipeline:
        raise qr.QueryRejected(str(pipeline["error"]), str(pipeline.get("message") or "invalid query"))
    displayed: list[dict[str, Any]] = []
    response = build_response(question, pipeline, citation_index, config, index_info, concept_mappings, displayed_cards=displayed)
    if not generate:
        return response
    return await add_grounded_answer(
        question, response, [] if pipeline.get("route") == "emergency" else displayed,
        generator=generator, generator_config=generator_config,
        claim_language=((pipeline.get("explain") or {}).get("language") or {}).get("language"),
        semantic_support=ag.semantic_support_from(index),
    )


def empty_lexicon(query_config: Mapping[str, Any]) -> Any:
    import lexicon as lx

    return lx.Lexicon([], query_config["lexicon"])


def classical_chunks(index_dir: Path) -> Sequence[Mapping[str, Any]]:
    path = Path(index_dir) / "collections" / "classical" / "chunks.jsonl"
    return read_jsonl(path) if path.exists() else []
