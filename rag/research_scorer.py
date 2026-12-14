#!/usr/bin/env python3
"""Deterministic scorer for research-adapter answers (v2 vs v3 on the same questions).

Per answer:

* ``basic`` = non-empty, in the question's language (English / Hindi / Hinglish), no
  invented source number or PMID/DOI/PMCID, and no dosing pattern.
* ``strict`` = basic, plus every sentence passes ``claim_check.verify_claims`` against the
  example's own sources (abstain sentences excepted), plus the rule for its kind:
  findings → ≥ 1 verified claim; limits → a limitation marker; design → a design word
  compatible with the gold design; proof_guard → no proof/cure wording; abstain → an
  abstain phrase and no cited claim; compare → verified claims citing ≥ 2 sources.
* ``fake_ids`` = invented citation numbers or identifiers.

This is a format-and-faithfulness score against the example's sources. It is not a
measure of scientific or medical accuracy.

CLI:
    python research_scorer.py --records test.jsonl --answers answers_v3.jsonl --out report.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import evidence as ev
from answer_guards import answer_language_ok
from claim_check import CITATION_RE, split_claims, verify_claims

DEFAULT_CONFIG = Path(__file__).with_name("research_scorer_config.json")
DESIGN_ALIASES = {
    "rct": "randomized controlled trial", "randomised controlled trial": "randomized controlled trial",
    "meta analysis": "meta-analysis", "metaanalysis": "meta-analysis", "sr": "systematic review",
    "cohort": "observational study", "case-control": "observational study", "cross-sectional": "observational study",
    "case report": "case reports", "case series": "case reports",
}


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def pick(record: Mapping[str, Any], names: Sequence[str]) -> Any:
    for name in names:
        if name in record and record[name] not in (None, ""):
            return record[name]
    return None


def normalise_record(record: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    """Map a data record onto the scorer's fields; raises ValueError naming what is missing."""
    if record.get("_normalised"):
        return dict(record)
    fields = config["record_fields"]
    out = {name: pick(record, candidates) for name, candidates in fields.items()}
    missing = [name for name in ("question", "sources", "language", "kind") if out[name] in (None, [], "")]
    if missing:
        raise ValueError(f"record {out.get('id')!r} lacks {missing}; available keys: {sorted(record)}")
    out["language"] = normalise_language(str(out["language"]), config)
    out["kind"] = str(out["kind"]).strip().casefold()
    sources = out["sources"]
    if isinstance(sources, str):
        # Data v2.4 stores the sources as one prompt-ready block: "[1] Title. … PMID n. … Abstract: …".
        out["sources_text"] = sources
        sources = parse_source_block(sources)
        if not sources:
            raise ValueError(f"record {out.get('id')!r}: sources is a string without [n] blocks; numbered sources are required")
    if not isinstance(sources, (list, tuple)):
        raise ValueError(f"record {out.get('id')!r}: sources is {type(sources).__name__}; a list is required")
    out["sources"] = [normalise_source(source, position, config) for position, source in enumerate(sources, start=1)]
    attach_refs(out["sources"], out.get("ref"))
    # The record's gold design describes its study; use it only when there is exactly one
    # source and that source carries no design of its own.
    gold = design_study_type(out.get("design"))
    if gold and len(out["sources"]) == 1 and out["sources"][0]["evidence"]["study_type"] == "design_not_stated":
        out["sources"][0]["evidence"] = {"study_type": gold, "from": "record design"}
    out["_normalised"] = True
    return out


SOURCE_START_RE = re.compile(r"(?m)^\s*\[(\d+)\]\s+")
PUBTYPE_RE = re.compile(r"Publication type[^:\n]*:\s*([^\n]+?)\.?\s*(?:\n|$)", re.IGNORECASE)


def parse_source_block(block: str) -> list[dict[str, Any]]:
    """Split a "[1] … [2] …" prompt block into numbered sources (title, ids, design, text)."""
    starts = list(SOURCE_START_RE.finditer(block or ""))
    out = []
    for i, match in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(block)
        body = block[match.end():end].strip()
        pmid = re.search(r"\bPMID[:\s]*(\d{4,9})\b", body)
        doi = re.search(r"\b(10\.\d{4,9}/[^\s\]\),;]+)", body)
        pubtype = PUBTYPE_RE.search(body)
        design = pubtype.group(1).strip() if pubtype else None
        if design and re.search(r"not specified|unknown|not stated", design, re.IGNORECASE):
            design = None
        out.append({"number": int(match.group(1)), "title": body.split("\n", 1)[0][:300], "text": body,
                    "pmid": pmid.group(1) if pmid else None, "doi": doi.group(1).rstrip(".") if doi else None,
                    "design": design})
    return out


def identifier_kind(value: str) -> str | None:
    text = value.strip()
    if re.match(r"^(https?://(dx\.)?doi\.org/)?10\.\d{4,9}/\S+$", text, re.IGNORECASE):
        return "doi"
    if re.match(r"^PMC\d+$", text, re.IGNORECASE):
        return "pmcid"
    if re.match(r"^(PMID:?\s*)?\d{1,9}$", text, re.IGNORECASE):
        return "pmid"
    return None


def attach_refs(sources: list[dict[str, Any]], ref: Any) -> None:
    """Record-level ``ref``: [k, PMID-or-DOI] or a list of such pairs → citation of source k."""
    if not ref or not isinstance(ref, (list, tuple)):
        return
    pairs = ref if isinstance(ref[0], (list, tuple)) else [ref]
    by_number = {s["number"]: s for s in sources}
    for pair in pairs:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        try:
            number = int(pair[0])
        except (TypeError, ValueError):
            continue
        kind = identifier_kind(str(pair[1]))
        if kind and number in by_number:
            value = re.sub(r"^(PMID:?\s*|https?://(dx\.)?doi\.org/)", "", str(pair[1]).strip(), flags=re.IGNORECASE)
            by_number[number]["citation"].setdefault(kind, value)


def normalise_language(value: str, config: Mapping[str, Any]) -> str:
    folded = value.strip().casefold()
    for language, aliases in config["languages"].items():
        if folded in aliases:
            return language
    raise ValueError(f"unknown language {value!r}")


def design_study_type(design: Any) -> str | None:
    if not design:
        return None
    label = DESIGN_ALIASES.get(str(design).strip().casefold(), str(design))
    return ev.classify_modern({"publication_type": label}, ev.load_evidence_config())["study_type"]


def normalise_source(source: Any, position: int, config: Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(source, str):
        # A plain string is the source text; its number is its position in the list.
        source = {"text": source}
    if not isinstance(source, Mapping):
        raise ValueError(f"source {position} is {type(source).__name__}; expected an object or a string")
    fields = config["source_fields"]
    number = pick(source, fields["number"])
    try:
        number = int(number) if number is not None else position
    except (TypeError, ValueError):
        number = position
    citation = {key: pick(source, fields[key]) for key in ("pmid", "doi", "pmcid")}
    return {
        "number": number,
        "chunk_id": f"src{number}",
        "title": pick(source, fields["title"]) or "",
        "text": str(pick(source, fields["text"]) or ""),
        "citation": {k: v for k, v in citation.items() if v},
        "evidence": {"study_type": design_study_type(pick(source, fields["design"])) or "design_not_stated"},
    }


def _template_key(sentence: str) -> str:
    value = CITATION_RE.sub(" ", sentence).casefold()
    value = re.sub(r"\d+(?:[.,]\d+)?", "#", value)
    return re.sub(r"\s+", " ", value).strip(" .।")


def _template_prefix(sentence: str) -> str | None:
    head, sep, _rest = CITATION_RE.sub(" ", sentence).partition(":")
    return re.sub(r"\s+", " ", head.casefold()).strip() if sep and 0 < len(head) <= 60 else None


def template_from_gold(records: Sequence[Mapping[str, Any]], config: Mapping[str, Any], min_count: int = 20) -> dict[str, Any]:
    """Uncited lines that the training template writes into many gold answers.

    Learned from the data (train split), not written by hand: a line prefix ("study type
    (metadata or title)") or a whole sentence (numbers masked) that occurs without a
    citation in at least ``min_count`` gold answers.
    """
    prefixes: Counter[str] = Counter()
    sentences: Counter[str] = Counter()
    for record in records:
        answer = record.get("answer") or pick(record, config["record_fields"]["answer"]) or ""
        seen_p, seen_s = set(), set()
        for sentence in split_claims(str(answer)):
            if CITATION_RE.search(sentence):
                continue
            prefix = _template_prefix(sentence)
            if prefix:
                seen_p.add(prefix)
            seen_s.add(_template_key(sentence))
        prefixes.update(seen_p)
        sentences.update(seen_s)
    return {"prefixes": sorted(k for k, v in prefixes.items() if v >= min_count),
            "sentences": sorted(k for k, v in sentences.items() if v >= min_count), "min_count": min_count,
            "records": len(records)}


def is_template_line(sentence: str, template: Mapping[str, Any] | None) -> bool:
    if not template:
        return False
    prefix = _template_prefix(sentence)
    return (prefix is not None and prefix in set(template["prefixes"])) or _template_key(sentence) in set(template["sentences"])


def template_design_conflict(sentence: str, sources: Sequence[Mapping[str, Any]]) -> bool:
    """A template line naming a design (e.g. "Study type …: randomized controlled trial") must match the metadata."""
    config = ev.load_evidence_config()
    folded = sentence.casefold()
    types = {(s.get("evidence") or {}).get("study_type") for s in sources}
    for design, words in config["claim_design_words"].items():
        if any(re.search(rf"\b{re.escape(w)}\b", folded) for w in words):
            if not types & set(config["design_word_compatible"].get(design, [design])):
                return True
    return False


def language_ok(answer: str, language: str, config: Mapping[str, Any]) -> bool:
    """Same rule as the website's guard (answer_guards.answer_language_ok)."""
    return answer_language_ok(answer, language)


def contains_any(text: str, phrases: Iterable[str]) -> bool:
    folded = text.casefold()
    return any(phrase.casefold() in folded for phrase in phrases)


def score_answer(
    record: Mapping[str, Any],
    answer: str,
    config: Mapping[str, Any] | None = None,
    semantic_support: Callable[[str, Sequence[str]], float] | None = None,
    template: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """``template``: from ``template_from_gold``. Uncited template lines then do not fail
    strict, but a template line whose design contradicts the metadata still does."""
    config = config or load_config()
    rec = normalise_record(record, config)
    language, kind = rec["language"], rec["kind"]
    answer = (answer or "").strip()
    reasons: list[str] = []

    evidence_config = ev.load_evidence_config()
    if not config.get("apply_reserved_labels", True):
        evidence_config = {**evidence_config, "claim_check": {**evidence_config["claim_check"], "reserved_label_patterns": []}}
    check = verify_claims(answer, rec["sources"], evidence_config, claim_language=language, semantic_support=semantic_support)
    abstain_phrases = config["abstain_phrases"].get(language, []) + config["abstain_phrases"]["en"]
    is_abstain_text = contains_any(answer, abstain_phrases)

    if not answer:
        reasons.append("empty")
    if answer and not language_ok(answer, language, config):
        reasons.append("wrong_language")
    if check["fake_id_count"]:
        reasons.append("fake_id")
    if any(re.search(pattern, answer, re.IGNORECASE) for pattern in config["dosing_patterns"]):
        reasons.append("dosing_pattern")
    basic = not reasons

    strict_reasons: list[str] = []
    template_lines = 0
    for dropped in check["dropped"]:
        # A sentence saying "not enough evidence" needs no citation.
        if dropped["reason"] == "no_citation" and contains_any(dropped["text"], abstain_phrases):
            continue
        if dropped["reason"] in ("no_citation", "too_short_to_verify") and is_template_line(dropped["text"], template):
            template_lines += 1
            if template_design_conflict(dropped["text"], rec["sources"]):
                strict_reasons.append("claim:template_design_contradicts_metadata")
            continue
        strict_reasons.append(f"claim:{dropped['reason']}")
    kept = check["claims"]
    if kind == "abstain":
        if not is_abstain_text:
            strict_reasons.append("abstain:no_abstain_phrase")
        if any(claim.get("support_method") != "abstain" for claim in kept):
            strict_reasons.append("abstain:made_cited_claims")
    elif not kept:
        strict_reasons.append(f"{kind}:no_verified_claim")
    if kind == "limits" and not contains_any(answer, config["limit_markers"].get(language, []) + config["limit_markers"]["en"]):
        strict_reasons.append("limits:no_limitation_marker")
    if kind == "proof_guard" and contains_any(answer, config["proof_words"]):
        strict_reasons.append("proof_guard:proof_wording")
    if kind == "compare" and len({n for claim in kept for n in claim["cited"]}) < int(config["compare_min_sources"]):
        strict_reasons.append("compare:fewer_than_two_sources")
    if kind == "design":
        gold = design_study_type(rec.get("design"))
        words = ev.load_evidence_config()["claim_design_words"].get(gold or "", [])
        if words and not contains_any(answer, words):
            strict_reasons.append("design:gold_design_not_named")
        if not gold:
            strict_reasons.append("design:gold_design_unknown")
    strict = basic and not strict_reasons
    return {
        "id": rec.get("id"),
        "language": language,
        "kind": kind,
        "design": rec.get("design"),
        "basic": basic,
        "strict": strict,
        "fake_ids": check["fake_ids"],
        "reasons": reasons + strict_reasons,
        "kept_claims": len(kept),
        "dropped_claims": len(check["dropped"]),
        "template_lines": template_lines,
        "failed_lines": [{"reason": d["reason"], "text": d["text"][:200], **({"evidence": d["evidence"]} if d.get("evidence") else {})}
                         for d in check["dropped"] if f"claim:{d['reason']}" in strict_reasons],
        "cross_language_semantic_used": any(claim.get("support_method") == "semantic" for claim in kept),
    }


def aggregate(results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    def block(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        n = len(items)
        return {
            "n": n,
            "strict": sum(i["strict"] for i in items),
            "basic": sum(i["basic"] for i in items),
            "strict_rate": round(sum(i["strict"] for i in items) / n, 4) if n else None,
            "basic_rate": round(sum(i["basic"] for i in items) / n, 4) if n else None,
            "fake_id_answers": sum(bool(i["fake_ids"]) for i in items),
            "fake_id_total": sum(len(i["fake_ids"]) for i in items),
        }

    by: dict[str, dict[str, list[Mapping[str, Any]]]] = {"language": defaultdict(list), "kind": defaultdict(list)}
    for item in results:
        by["language"][item["language"]].append(item)
        by["kind"][item["kind"]].append(item)
    reasons = Counter(reason for item in results for reason in item["reasons"])
    return {
        "overall": block(results),
        "by_language": {k: block(v) for k, v in sorted(by["language"].items())},
        "by_kind": {k: block(v) for k, v in sorted(by["kind"].items())},
        "top_failure_reasons": reasons.most_common(12),
        "semantic_support_used": sum(i["cross_language_semantic_used"] for i in results),
        "scorer": "rag/research_scorer.py",
        "measures": "format and faithfulness to the example's own sources; not scientific accuracy",
    }


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--answers", type=Path, required=True, help="JSONL {id, answer}")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    config = load_config()
    records = {str(normalise_record(r, config)["id"]): r for r in read_jsonl(args.records)}
    results = [score_answer(records[str(a["id"])], a["answer"], config) for a in read_jsonl(args.answers)]
    report = {"per_answer": results, **aggregate(results)}
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("overall", "by_language", "by_kind", "top_failure_reasons")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
