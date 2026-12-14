#!/usr/bin/env python3
"""Turn an owner-supplied keyword-mapping file into local, reviewable outputs (no data in the repo).

    python3 tools/keyword_mapping_outputs.py --data <file> --out <dir outside the repo> \
        --reviewer "<name as given by the owner>" --review-date YYYY-MM-DD \
        [--alias "Jihva Nirlekhan=Jihva Nirlekhana"] [--exclude-from-approval "<term>"]

Writes to --out:

* ``review_part1_original.csv``: reviewer-CSV rows (decision=y) for STATUS O rows only, minus
  excluded terms, for ``lexicon.py import-review``. Nothing is imported by this script.
* ``concept_mapping_proposals.jsonl``: one proposal per PART1 term; PART3 labels become
  ``proposed_label`` (partial/direct, direct with a practice-level scope note); all other terms
  ``unclear``. Status is always ``proposed``.
* ``classical_search_terms.json``: PART2 spelling variants and chapter pointers, status
  ``proposed``, ``verified: false``. Pointers are never citations until checked against an edition.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rag"))

import concept_mapping as cm  # noqa: E402
import keyword_mapping as km  # noqa: E402

DIRECT_SCOPE = "practice level only; classical rationale is a separate concept"


def review_rows(parsed: dict, aliases: dict, reviewer: str, date: str, exclude: set[str], note: str) -> tuple[str, dict]:
    pairs = km.pairs(parsed["part1"], aliases)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["term", "target_term", "relation", "decision", "reviewer", "date", "note"], lineterminator="\n")
    writer.writeheader()
    counts = {"approve_rows": 0, "kept_proposed_added": 0, "kept_proposed_excluded": 0}
    for pair in pairs:
        if pair["row_status"] != "original":
            counts["kept_proposed_added"] += 1
        elif pair["name"] in exclude:
            counts["kept_proposed_excluded"] += 1
        else:
            counts["approve_rows"] += 1
            writer.writerow({"term": pair["name"], "target_term": pair["keyword"], "relation": "approximate",
                             "decision": "y", "reviewer": reviewer, "date": date, "note": note})
    return buffer.getvalue(), counts


def mapping_proposals(parsed: dict, aliases: dict, source_id: str) -> list[dict]:
    labels = {}
    for item in parsed["part3"]:
        for term in [t.strip() for t in item["term"].split(" and ")]:
            labels[km.canonical(term, aliases)] = item
    out = []
    for row in parsed["part1"]:
        concept = km.canonical(row["names"][0], aliases)
        label = labels.get(concept) or next((labels[n] for n in row["names"] if n in labels), None)
        modern = row["gloss"] or "; ".join(row["keywords"][:3])
        evidence = label["note"] if label else None
        proposal = cm.propose(" / ".join(row["names"]), modern, label["label"] if label else "unclear",
                              f"owner_file_author:{source_id}", evidence)
        proposal["scope"] = DIRECT_SCOPE if label and label["label"] == "direct" else None
        proposal["note"] = "File author's suggestion, not a reviewer decision." if label else "No label in the file; default unclear."
        out.append(proposal)
    return out


def classical_terms(parsed: dict) -> list[dict]:
    out = []
    for item in parsed["part2"]:
        out.append({
            "topic": item["topic"],
            "spelling_variants": [{"names": names, "status": "proposed"} for names in item["spellings"]],
            "pointers": [{"text": text, "status": "proposed", "verified": False,
                          "verification": "check chapter and numbering against the chosen edition before citing"}
                         for text in item["pointers"]],
        })
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--review-date", required=True)
    parser.add_argument("--note", default="")
    parser.add_argument("--alias", action="append", default=[])
    parser.add_argument("--exclude-from-approval", action="append", default=[])
    args = parser.parse_args(argv)
    # Owner data may live in the private repository only under data/ (see data/owner/README.md).
    for path in (args.data, args.out):
        resolved = path.resolve()
        if resolved.is_relative_to(ROOT) and not resolved.is_relative_to(ROOT / "data"):
            print(f"refusing: {path} is inside the repository but not under data/")
            return 2
    aliases = dict(item.split("=", 1) for item in args.alias)
    parsed = km.parse(args.data.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    csv_text, counts = review_rows(parsed, aliases, args.reviewer, args.review_date, set(args.exclude_from_approval), args.note)
    (args.out / "review_part1_original.csv").write_text(csv_text, encoding="utf-8")
    proposals = mapping_proposals(parsed, aliases, args.source_id)
    (args.out / "concept_mapping_proposals.jsonl").write_text(
        "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in proposals), encoding="utf-8")
    (args.out / "classical_search_terms.json").write_text(json.dumps(classical_terms(parsed), ensure_ascii=False, indent=1), encoding="utf-8")
    labels: dict[str, int] = {}
    for p in proposals:
        labels[p["proposed_label"]] = labels.get(p["proposed_label"], 0) + 1
    print(json.dumps({"pairs": len(km.pairs(parsed["part1"], aliases)), **counts, "mapping_proposals": len(proposals),
                      "proposed_labels": labels, "classical_topics": len(parsed["part2"])}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
