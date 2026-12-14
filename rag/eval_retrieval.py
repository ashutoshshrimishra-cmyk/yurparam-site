#!/usr/bin/env python3
"""Retrieval evaluation (ported and adapted from AACHARYA tools/eval_retrieval.py, MIT).

Gold file (JSONL or a JSON list), one item per question:

    {"id": "q01", "question": "...", "expected_ids": ["Ca.1.1.3", "PMID:12345678"], "answerable": true,
     "language": "en", "split": "dev"}

* ``expected_ids`` may name a chunk ID, record ID, PMID (``PMID:…`` or bare digits), DOI,
  or a classical reference (``Ca.1.1.3``). A trailing ``*`` matches a prefix (``Ca.1.1.*``).
* ``answerable: false`` means the right behaviour is to abstain (``expected_ids`` empty).
* ``split`` is optional. Without it the split is fixed by a hash of the ID (about 30 % test),
  so it never changes when questions are added.

Metrics, overall, per language and per collection: hit@1, hit@3, recall@k, MRR (over
answerable items) and abstention accuracy (over all items), with Wilson 95 % intervals for
the proportions. Scores are never compared across collections: each collection is ranked on
its own, and the overall rank of a question is its best rank in any collection.

The test split is for the final report only. ``evaluate(split="test")`` needs
``allow_test=True``; tuning helpers (``sweep_abstain_threshold``) refuse the test split.
Real gold questions must stay outside the repository (``eval_private/`` is gitignored); the
CLI refuses a gold file inside the repo unless its name contains ``synthetic``.

Numbers produced here describe retrieval on the given gold set only. They are not a measure
of answer accuracy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_SHARE = 30  # percent of items in the fixed test split
SearchFn = Callable[[str, int], Mapping[str, Sequence[Mapping[str, Any]]]]
AbstainFn = Callable[[str, Mapping[str, Sequence[Mapping[str, Any]]]], bool]


class EvalError(ValueError):
    pass


# --- gold ---------------------------------------------------------------------------------


def read_gold(path: Path) -> list[dict[str, Any]]:
    text = Path(path).read_text(encoding="utf-8")
    items = json.loads(text) if text.lstrip().startswith("[") else [json.loads(line) for line in text.splitlines() if line.strip()]
    seen: set[str] = set()
    for item in items:
        for key in ("id", "question", "expected_ids", "answerable"):
            if key not in item:
                raise EvalError(f"gold item {item.get('id')!r} lacks {key!r}")
        if item["id"] in seen:
            raise EvalError(f"duplicate gold id {item['id']!r}")
        seen.add(item["id"])
        if item["answerable"] and not item["expected_ids"]:
            raise EvalError(f"gold item {item['id']!r} is answerable but has no expected_ids")
        if not item["answerable"] and item["expected_ids"]:
            raise EvalError(f"gold item {item['id']!r} is not answerable but lists expected_ids")
        if item.get("split") not in (None, "dev", "test"):
            raise EvalError(f"gold item {item['id']!r}: split must be dev or test")
    return items


def fixed_split(item: Mapping[str, Any]) -> str:
    if item.get("split"):
        return str(item["split"])
    bucket = int(hashlib.sha256(str(item["id"]).encode("utf-8")).hexdigest(), 16) % 100
    return "test" if bucket < TEST_SHARE else "dev"


def select_split(items: Sequence[Mapping[str, Any]], split: str) -> list[Mapping[str, Any]]:
    if split == "all":
        return list(items)
    return [item for item in items if fixed_split(item) == split]


# --- matching -----------------------------------------------------------------------------


def hit_ids(hit: Mapping[str, Any]) -> set[str]:
    """Every identifier a hit can be named by."""
    chunk = hit.get("chunk") if isinstance(hit.get("chunk"), Mapping) else hit
    ids = {str(chunk.get(key)) for key in ("chunk_id", "record_id", "id") if chunk.get(key)}
    citation = chunk.get("citation") or {}
    if citation.get("pmid"):
        ids |= {str(citation["pmid"]), f"PMID:{citation['pmid']}"}
    if citation.get("doi"):
        ids.add(str(citation["doi"]).casefold())
    if citation.get("pmcid"):
        ids.add(str(citation["pmcid"]))
    reference = chunk.get("reference") or {}
    for key in ("canonical_reference", "internal_reference"):
        if reference.get(key):
            ids.add(str(reference[key]))
    return ids


def matches(ids: set[str], expected: str) -> bool:
    expected = str(expected).strip()
    if expected.startswith("10.") or expected.casefold().startswith("doi:"):
        expected = expected.split(":", 1)[-1].casefold() if expected.casefold().startswith("doi:") else expected.casefold()
    if expected.endswith("*"):
        return any(i.startswith(expected[:-1]) for i in ids)
    return expected in ids


def first_rank(hits: Sequence[Mapping[str, Any]], expected_ids: Sequence[str]) -> int | None:
    for rank, hit in enumerate(hits, start=1):
        if any(matches(hit_ids(hit), e) for e in expected_ids):
            return rank
    return None


def found_expected(hits: Sequence[Mapping[str, Any]], expected_ids: Sequence[str]) -> set[str]:
    ids = set().union(*(hit_ids(h) for h in hits)) if hits else set()
    return {e for e in expected_ids if matches(ids, e)}


# --- statistics ---------------------------------------------------------------------------


def wilson(successes: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """Wilson score interval for a proportion (95 % by default)."""
    if n == 0:
        return None
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def proportion(successes: int, n: int) -> dict[str, Any]:
    return {"value": round(successes / n, 4) if n else None, "successes": successes, "n": n, "wilson95": wilson(successes, n)}


# --- evaluation ---------------------------------------------------------------------------


def no_hits_abstains(question: str, results: Mapping[str, Sequence[Mapping[str, Any]]]) -> bool:
    return not any(results.values())


def tier_abstains(config: Mapping[str, Any] | None = None) -> AbstainFn:
    """Abstain when the evidence tier is "none" (the same rule the research API uses)."""
    import evidence_tiers as et

    def abstain(question: str, results: Mapping[str, Sequence[Mapping[str, Any]]]) -> bool:
        return et.tiers_for(question, results, config)["overall"] == "none"

    return abstain


def score_item(item: Mapping[str, Any], results: Mapping[str, Sequence[Mapping[str, Any]]], k: int,
               abstained: bool) -> dict[str, Any]:
    expected = list(item["expected_ids"])
    per_collection = {}
    for collection, hits in results.items():
        top = list(hits)[:k]
        per_collection[collection] = {
            "rank": first_rank(top, expected) if expected else None,
            "found": sorted(found_expected(top, expected)) if expected else [],
            "returned": len(top),
        }
    ranks = [block["rank"] for block in per_collection.values() if block["rank"]]
    found = set().union(*(set(block["found"]) for block in per_collection.values())) if per_collection else set()
    return {
        "id": item["id"],
        "language": item.get("language") or "und",
        "answerable": bool(item["answerable"]),
        "expected": expected,
        "rank": min(ranks) if ranks else None,
        "recall_at_k": round(len(found) / len(expected), 4) if expected else None,
        "abstained": abstained,
        "abstention_correct": abstained == (not item["answerable"]),
        "per_collection": per_collection,
    }


def aggregate(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    answerable = [r for r in rows if r["answerable"]]
    n = len(answerable)
    h1 = sum(1 for r in answerable if r["rank"] == 1)
    h3 = sum(1 for r in answerable if r["rank"] and r["rank"] <= 3)
    return {
        "n": len(rows),
        "n_answerable": n,
        "hit@1": proportion(h1, n),
        "hit@3": proportion(h3, n),
        "recall@k": round(sum(r["recall_at_k"] for r in answerable) / n, 4) if n else None,
        "mrr": round(sum(1.0 / r["rank"] for r in answerable if r["rank"]) / n, 4) if n else None,
        "abstention_accuracy": proportion(sum(r["abstention_correct"] for r in rows), len(rows)),
    }


def per_collection_aggregate(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    out = {}
    collections = sorted({c for r in rows for c in r["per_collection"]})
    for collection in collections:
        answerable = [r for r in rows if r["answerable"] and collection in r["per_collection"]]
        n = len(answerable)
        ranks = [r["per_collection"][collection]["rank"] for r in answerable]
        found_any = [r for r in answerable if r["per_collection"][collection]["found"]]
        out[collection] = {
            "n_answerable": n,
            "hit@1": proportion(sum(1 for x in ranks if x == 1), n),
            "hit@3": proportion(sum(1 for x in ranks if x and x <= 3), n),
            "mrr": round(sum(1.0 / x for x in ranks if x) / n, 4) if n else None,
            "items_with_any_expected": len(found_any),
            "note": "an item counts here only if its expected IDs live in this collection",
        }
    return out


def evaluate(
    gold: Sequence[Mapping[str, Any]],
    search: SearchFn,
    *,
    k: int = 10,
    split: str = "dev",
    allow_test: bool = False,
    abstain: AbstainFn = no_hits_abstains,
) -> dict[str, Any]:
    if split in ("test", "all") and not allow_test:
        raise EvalError("the test split is for the final report only; pass allow_test=True deliberately")
    items = select_split(gold, split)
    rows = []
    for item in items:
        results = search(str(item["question"]), k)
        rows.append(score_item(item, results, k, abstain(str(item["question"]), results)))
    by_language: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_language[row["language"]].append(row)
    return {
        "split": split,
        "k": k,
        "overall": aggregate(rows),
        "by_language": {language: aggregate(group) for language, group in sorted(by_language.items())},
        "by_collection": per_collection_aggregate(rows),
        "rows": rows,
        "note": "Retrieval on this gold set only; not answer accuracy. Collections are ranked separately.",
    }


def sweep_abstain_threshold(
    gold: Sequence[Mapping[str, Any]], search: SearchFn, score_of: Callable[[Mapping[str, Sequence[Mapping[str, Any]]]], float],
    thresholds: Iterable[float], *, k: int = 10, split: str = "dev",
) -> list[dict[str, Any]]:
    """Abstention accuracy for each threshold, on the dev split only (tuning never touches test)."""
    if split != "dev":
        raise EvalError("tuning is allowed on the dev split only")
    items = select_split(gold, "dev")
    cached = [(item, search(str(item["question"]), k)) for item in items]
    table = []
    for threshold in thresholds:
        correct = sum((score_of(results) < threshold) == (not item["answerable"]) for item, results in cached)
        table.append({"threshold": threshold, **proportion(correct, len(cached))})
    return table


# --- unified index adapter ------------------------------------------------------------------


def index_search(index: Any, collections: Sequence[str] = ("classical", "modern")) -> SearchFn:
    def search(question: str, k: int) -> dict[str, list[dict[str, Any]]]:
        return {name: [dict(hit.chunk) for hit in index.search(name, question, top_k=k)] for name in collections}

    return search


def inside_repo(path: Path) -> bool:
    try:
        Path(path).resolve().relative_to(REPO_ROOT)
        return True
    except ValueError:
        return False


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gold", type=Path, required=True, help="gold JSONL, kept outside the repo")
    parser.add_argument("--index-dir", type=Path, required=True)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--split", choices=("dev", "test", "all"), default="dev")
    parser.add_argument("--final-test-run", action="store_true", help="required for --split test/all")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if inside_repo(args.gold) and "synthetic" not in args.gold.name:
        print(f"refusing: {args.gold} is inside the repository; keep real gold questions outside it (e.g. eval_private/)")
        return 2
    import unified_index as ui

    index = ui.open_unified_index(args.index_dir, ui.load_config())
    import research_api as ra

    report = evaluate(read_gold(args.gold), index_search(index), k=args.k, split=args.split, allow_test=args.final_test_run,
                      abstain=tier_abstains(ra.load_config()))
    summary = {key: report[key] for key in ("split", "k", "overall", "by_language", "by_collection")}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
