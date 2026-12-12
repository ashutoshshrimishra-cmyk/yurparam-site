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
from claim_check import deva_ratio, verify_claims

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
        raise ValueError(f"record {out.get('id')!r}: sources is a single string; numbered sources are required")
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


def language_ok(answer: str, language: str, config: Mapping[str, Any]) -> bool:
    ratio = deva_ratio(re.sub(r"\[[^\]]*\]", " ", answer))
    if language == "hi":
        return ratio >= 0.5
    # English and Hinglish are written in Latin script.
    return ratio < 0.1


def contains_any(text: str, phrases: Iterable[str]) -> bool:
    folded = text.casefold()
    return any(phrase.casefold() in folded for phrase in phrases)


def score_answer(
    record: Mapping[str, Any],
    answer: str,
    config: Mapping[str, Any] | None = None,
    semantic_support: Callable[[str, Sequence[str]], float] | None = None,
) -> dict[str, Any]:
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
    for dropped in check["dropped"]:
        # A sentence saying "not enough evidence" needs no citation.
        if dropped["reason"] == "no_citation" and contains_any(dropped["text"], abstain_phrases):
            continue
        strict_reasons.append(f"claim:{dropped['reason']}")
    kept = check["claims"]
    if kind == "abstain":
        if not is_abstain_text:
            strict_reasons.append("abstain:no_abstain_phrase")
        if kept:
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
