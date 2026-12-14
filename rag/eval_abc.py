#!/usr/bin/env python3
"""A/B/C evaluation harness (M6) on expert questions, with a blinded expert review.

Systems (any callable ``question -> response dict``):

* **A**: AyurParam alone (answer text, no sources).
* **B**: dual-source RAG (retrieved modern + classical sources, verified summary).
* **C**: full pipeline (B + study extraction, evidence matrix, concept bridges, gap candidates).

Steps:

1. ``run_systems`` answers every question with every system and computes the automatic
   metrics: retrieval recall@k (if the question lists ``expected_ids``) and citation validity
   (share of answer sentences that pass ``claim_check`` against the response's own sources,
   and invented IDs).
2. ``export_blinded`` writes one CSV row per (question, system) under a random item code, in
   a shuffled order, and a separate key file (code → system). Reviewers see no system names.
3. ``import_reviews`` reads the filled CSV with the key and reports per system: usefulness
   (1–5, mean with 95 % CI), extraction accuracy, mapping agreement, gap precision and
   false-gap rate (Wilson 95 % CIs), relevance, expert citation validity.

Question files and filled reviews are private: the CLI refuses paths inside the repository
unless the file name contains ``synthetic``. The numbers describe these questions and these
reviewers only.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import claim_check as cc
import eval_retrieval as er

SystemFn = Callable[[str], Mapping[str, Any]]
REVIEW_COLUMNS = [
    "item_code", "question_id", "question", "answer", "sources", "classical_refs", "evidence_matrix", "concept_bridges", "gaps",
    "relevance_0_3", "usefulness_1_5", "citations_valid_y_n_na",
    "extraction_fields_correct", "extraction_fields_total",
    "mapping_agree", "mapping_total", "gaps_true", "gaps_false",
    "note", "reviewer", "date",
]


class HarnessError(ValueError):
    pass


B_FIELDS = ("answer", "sources", "classical_refs", "findings")


def system_a(generate: Callable[[str], str]) -> SystemFn:
    """AyurParam alone: the model's answer, no retrieval."""
    return lambda question: {"answer": str(generate(question) or "")}


def system_b(research: Callable[[str], Mapping[str, Any]], summarise: Callable[[str, Mapping[str, Any]], str] | None = None) -> SystemFn:
    """Dual-source RAG: retrieved sources and classical references, plus a summary if a generator is given."""
    def run(question: str) -> dict[str, Any]:
        response = dict(research(question))
        out = {k: response.get(k) for k in B_FIELDS}
        if summarise is not None:
            out["answer"] = summarise(question, response)
        return out
    return run


def system_c(research: Callable[[str], Mapping[str, Any]], summarise: Callable[[str, Mapping[str, Any]], str] | None = None) -> SystemFn:
    """Full pipeline: B plus evidence matrix, concept bridges and gap candidates."""
    def run(question: str) -> dict[str, Any]:
        response = dict(research(question))
        if summarise is not None:
            response["answer"] = summarise(question, response)
        return response
    return run


def read_questions(path: Path) -> list[dict[str, Any]]:
    text = Path(path).read_text(encoding="utf-8")
    items = json.loads(text) if text.lstrip().startswith("[") else [json.loads(line) for line in text.splitlines() if line.strip()]
    ids = [item.get("id") for item in items]
    if any(not i for i in ids) or len(set(ids)) != len(ids) or any(not item.get("question") for item in items):
        raise HarnessError("every question needs a unique id and a question text")
    return items


def response_hits(response: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Sources and classical references of a response, in the shape eval_retrieval matches against."""
    hits = [{"chunk_id": f"src{s.get('number')}", "citation": {"pmid": s.get("pmid"), "doi": s.get("doi")}}
            for s in response.get("sources") or []]
    hits += [{"chunk_id": f"cls{i}", "reference": {"canonical_reference": r.get("canonical_reference")}}
             for i, r in enumerate(response.get("classical_refs") or [], start=1)]
    return hits


def citation_validity(response: Mapping[str, Any]) -> dict[str, Any]:
    answer = str(response.get("answer") or "")
    sentences = cc.split_claims(answer)
    if not sentences:
        return {"sentences": 0, "verified": 0, "share": None, "fake_ids": []}
    cards = [{"number": s.get("number"), "chunk_id": f"src{s.get('number')}", "text": s.get("text") or s.get("abstract") or "",
              "citation": {"pmid": s.get("pmid"), "doi": s.get("doi")}, "evidence": {"study_type": s.get("study_type")}}
             for s in response.get("sources") or [] if s.get("number") is not None]
    result = cc.verify_claims(answer, cards)
    return {"sentences": len(sentences), "verified": len(result["claims"]),
            "share": round(len(result["claims"]) / len(sentences), 4), "fake_ids": result["fake_ids"]}


def run_systems(questions: Sequence[Mapping[str, Any]], systems: Mapping[str, SystemFn], k: int = 10) -> list[dict[str, Any]]:
    runs = []
    for item in questions:
        for name, system in systems.items():
            response = dict(system(str(item["question"])) or {})
            hits = response_hits(response)[:k]
            expected = list(item.get("expected_ids") or [])
            recall = (round(len(er.found_expected(hits, expected)) / len(expected), 4) if expected else None)
            runs.append({"question_id": item["id"], "question": item["question"], "language": item.get("language"),
                         "topic": item.get("topic"), "system": name, "response": response,
                         "auto": {"recall_at_k": recall, "rank": er.first_rank(hits, expected) if expected else None,
                                  "citation_validity": citation_validity(response)}})
    return runs


def _render(items: Sequence[Mapping[str, Any]] | None, keys: Sequence[str]) -> str:
    return " | ".join("; ".join(str(item.get(k)) for k in keys if item.get(k) not in (None, "")) for item in items or [])


def export_blinded(runs: Sequence[Mapping[str, Any]], seed: int = 20261214) -> tuple[str, dict[str, str]]:
    rng = random.Random(seed)
    rows, key = [], {}
    by_question: dict[str, list[Mapping[str, Any]]] = {}
    for run in runs:
        by_question.setdefault(str(run["question_id"]), []).append(run)
    for question_id in sorted(by_question):
        group = list(by_question[question_id])
        rng.shuffle(group)
        for run in group:
            code = f"I{rng.randrange(16**6):06x}"
            while code in key:
                code = f"I{rng.randrange(16**6):06x}"
            key[code] = str(run["system"])
            response = run["response"]
            rows.append({
                "item_code": code, "question_id": question_id, "question": run["question"],
                "answer": response.get("answer") or "",
                "sources": _render(response.get("sources"), ("number", "title", "year", "study_type", "url")),
                "classical_refs": _render(response.get("classical_refs"), ("reference", "text")),
                "evidence_matrix": _render((response.get("evidence_matrix") or {}).get("studies"),
                                           ("evidence_id", "design", "population_n", "exposure_intervention", "comparator", "outcomes")),
                "concept_bridges": _render(response.get("concept_bridges"), ("classical_term", "modern_term", "label")),
                "gaps": _render(response.get("gap_candidates"), ("rule_id", "statement")),
            })
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=REVIEW_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column, "") for column in REVIEW_COLUMNS})
    return buffer.getvalue(), key


def _int(value: Any) -> int | None:
    text = str(value or "").strip()
    return int(text) if text.lstrip("-").isdigit() else None


def mean_ci(values: Sequence[float]) -> dict[str, Any]:
    n = len(values)
    if not n:
        return {"mean": None, "n": 0, "ci95": None}
    mean = sum(values) / n
    if n < 2:
        return {"mean": round(mean, 3), "n": n, "ci95": None}
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
    half = 1.959964 * sd / math.sqrt(n)
    return {"mean": round(mean, 3), "n": n, "ci95": (round(mean - half, 3), round(mean + half, 3))}


def import_reviews(csv_text: str, key: Mapping[str, str], runs: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    per: dict[str, dict[str, list[float] | int]] = {}
    errors = []
    for number, row in enumerate(csv.DictReader(io.StringIO(csv_text)), start=2):
        code = (row.get("item_code") or "").strip()
        if not any((row.get(c) or "").strip() for c in ("relevance_0_3", "usefulness_1_5", "citations_valid_y_n_na")):
            continue
        if code not in key:
            errors.append(f"line {number}: unknown item_code {code!r}")
            continue
        if not (row.get("reviewer") or "").strip() or not (row.get("date") or "").strip():
            errors.append(f"line {number}: reviewer and date are required")
            continue
        usefulness, relevance = _int(row.get("usefulness_1_5")), _int(row.get("relevance_0_3"))
        if usefulness is not None and not 1 <= usefulness <= 5 or relevance is not None and not 0 <= relevance <= 3:
            errors.append(f"line {number}: usefulness must be 1-5 and relevance 0-3")
            continue
        block = per.setdefault(key[code], {"usefulness": [], "relevance": [], "cit_yes": 0, "cit_n": 0, "ext_ok": 0, "ext_n": 0,
                                           "map_ok": 0, "map_n": 0, "gap_true": 0, "gap_false": 0, "rows": 0})
        block["rows"] += 1
        if usefulness is not None:
            block["usefulness"].append(usefulness)
        if relevance is not None:
            block["relevance"].append(relevance)
        citation = (row.get("citations_valid_y_n_na") or "").strip().casefold()
        if citation in ("y", "n"):
            block["cit_n"] += 1
            block["cit_yes"] += citation == "y"
        for ok, total, a, b in (("ext_ok", "ext_n", "extraction_fields_correct", "extraction_fields_total"),
                                ("map_ok", "map_n", "mapping_agree", "mapping_total")):
            good, all_ = _int(row.get(a)), _int(row.get(b))
            if good is not None and all_ is not None:
                if not 0 <= good <= all_:
                    errors.append(f"line {number}: {a} must be between 0 and {b}")
                    continue
                block[ok] += good
                block[total] += all_
        block["gap_true"] += _int(row.get("gaps_true")) or 0
        block["gap_false"] += _int(row.get("gaps_false")) or 0
    if errors:
        raise HarnessError(f"{len(errors)} invalid rows; nothing scored. First: {errors[:3]}")
    auto: dict[str, dict[str, list[float]]] = {}
    for run in runs:
        slot = auto.setdefault(str(run["system"]), {"recall": [], "cit": []})
        if run["auto"]["recall_at_k"] is not None:
            slot["recall"].append(run["auto"]["recall_at_k"])
        if run["auto"]["citation_validity"]["share"] is not None:
            slot["cit"].append(run["auto"]["citation_validity"]["share"])
    report = {}
    for system in sorted(set(per) | set(auto)):
        block = per.get(system) or {"usefulness": [], "relevance": [], "cit_yes": 0, "cit_n": 0, "ext_ok": 0, "ext_n": 0,
                                    "map_ok": 0, "map_n": 0, "gap_true": 0, "gap_false": 0, "rows": 0}
        gaps = block["gap_true"] + block["gap_false"]
        slot = auto.get(system) or {"recall": [], "cit": []}
        report[system] = {
            "reviewed_items": block["rows"],
            "usefulness_1_5": mean_ci(block["usefulness"]),
            "relevance_0_3": mean_ci(block["relevance"]),
            "citation_validity_expert": er.proportion(block["cit_yes"], block["cit_n"]),
            "extraction_accuracy": er.proportion(block["ext_ok"], block["ext_n"]),
            "mapping_agreement": er.proportion(block["map_ok"], block["map_n"]),
            "gap_precision": er.proportion(block["gap_true"], gaps),
            "false_gap_rate": er.proportion(block["gap_false"], gaps),
            "retrieval_recall_at_k_auto": mean_ci(slot["recall"]),
            "citation_validity_auto": mean_ci(slot["cit"]),
        }
    return {"systems": report, "note": "On these questions and reviewers only; not a general accuracy claim."}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    score = sub.add_parser("score", help="score a filled blinded review CSV")
    score.add_argument("--reviews", type=Path, required=True)
    score.add_argument("--key", type=Path, required=True)
    score.add_argument("--runs", type=Path, help="runs JSON from run_systems (for automatic metrics)")
    args = parser.parse_args(argv)
    for path in (args.reviews, args.key):
        if er.inside_repo(path) and "synthetic" not in path.name:
            print(f"refusing: {path} is inside the repository; keep expert files outside it")
            return 2
    runs = json.loads(args.runs.read_text(encoding="utf-8")) if args.runs else []
    report = import_reviews(args.reviews.read_text(encoding="utf-8"), json.loads(args.key.read_text(encoding="utf-8")), runs)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
