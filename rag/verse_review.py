#!/usr/bin/env python3
"""Reviewer check of verse text against the printed book (classical pilot).

* ``export``: a seeded random sample (default 20) of verse-table rows as CSV. The reviewer
  fills ``decision`` (ok / error), ``error_note``, ``reviewer`` and ``date``.
* ``import``: validates the filled CSV and appends one JSON line per decision to an
  append-only review log. Nothing is overwritten; the latest decision per row wins.
* Rows whose latest decision is ``error`` are hidden by ``sanskrit_search.VerseIndex``.

The CSV and the log contain third-party verse text. Keep them outside the repo (or in the
gitignored ``verse_review/`` folder) until the licence decision allows publishing.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

COLUMNS = ["row_id", "reference", "display_reference", "unit_type", "text_iast", "text_devanagari_machine", "source_url",
           "decision", "error_note", "reviewer", "date"]
DECISIONS = {"ok", "error"}


class ReviewError(ValueError):
    pass


def text_hash(row: Mapping[str, Any]) -> str:
    return hashlib.sha256(str(row["text_iast"]).encode("utf-8")).hexdigest()[:16]


def sample_rows(rows: Sequence[Mapping[str, Any]], size: int, seed: int) -> list[Mapping[str, Any]]:
    if size > len(rows):
        raise ReviewError(f"sample of {size} requested from {len(rows)} rows")
    picked = random.Random(seed).sample(range(len(rows)), size)
    return [rows[i] for i in sorted(picked)]


def export_csv(rows: Sequence[Mapping[str, Any]], size: int = 20, seed: int = 20261212) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in sample_rows(rows, size, seed):
        writer.writerow({
            "row_id": row["row_id"], "reference": row["reference"], "display_reference": row["display_reference"]["label"],
            "unit_type": row["unit_type"], "text_iast": row["text_iast"], "text_devanagari_machine": row.get("text_deva") or "",
            "source_url": row["source_url"], "decision": "", "error_note": "", "reviewer": "", "date": "",
        })
    return buffer.getvalue()


def import_csv(csv_text: str, rows: Sequence[Mapping[str, Any]], log_path: Path, imported_by: str = "verse_review.py import") -> dict[str, Any]:
    by_id = {row["row_id"]: row for row in rows}
    reader = csv.DictReader(io.StringIO(csv_text))
    missing = [c for c in ("row_id", "reference", "decision", "reviewer", "date") if c not in (reader.fieldnames or [])]
    if missing:
        raise ReviewError(f"CSV lacks columns {missing}")
    entries, errors, blank = [], [], 0
    now = datetime.now(timezone.utc).isoformat()
    for number, item in enumerate(reader, start=2):
        decision = (item.get("decision") or "").strip().casefold()
        if not decision:
            blank += 1
            continue
        row = by_id.get((item.get("row_id") or "").strip())
        if decision not in DECISIONS:
            errors.append(f"line {number}: decision {decision!r} is not ok/error")
        elif row is None:
            errors.append(f"line {number}: unknown row_id {item.get('row_id')!r}")
        elif row["reference"] != (item.get("reference") or "").strip():
            errors.append(f"line {number}: reference {item.get('reference')!r} does not match row {row['reference']}")
        elif not (item.get("reviewer") or "").strip() or not (item.get("date") or "").strip():
            errors.append(f"line {number}: reviewer and date are required")
        elif decision == "error" and not (item.get("error_note") or "").strip():
            errors.append(f"line {number}: an error needs an error_note")
        else:
            entries.append({
                "row_id": row["row_id"], "reference": row["reference"], "decision": decision,
                "error_note": (item.get("error_note") or "").strip(), "reviewer": item["reviewer"].strip(),
                "date": item["date"].strip(), "text_hash": text_hash(row), "imported_at": now, "imported_by": imported_by,
            })
    if errors:
        raise ReviewError(f"{len(errors)} invalid rows; nothing imported. First: {errors[:3]}")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"imported": len(entries), "ok": sum(e["decision"] == "ok" for e in entries),
            "error": sum(e["decision"] == "error" for e in entries), "blank": blank, "log": str(log_path)}


def latest_reviews(log_path: Path | None, rows: Sequence[Mapping[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Latest decision per row. An ``ok`` given for different text is marked stale and not counted."""
    if not log_path or not Path(log_path).exists():
        return {}
    current = {row["row_id"]: text_hash(row) for row in rows} if rows is not None else {}
    latest: dict[str, dict[str, Any]] = {}
    with Path(log_path).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                entry = json.loads(line)
                latest[entry["row_id"]] = entry
    for row_id, entry in latest.items():
        if current and row_id in current and current[row_id] != entry["text_hash"] and entry["decision"] == "ok":
            latest[row_id] = {**entry, "decision": "stale", "stale_reason": "verse text changed since review"}
    return latest


def main(argv: Sequence[str] | None = None) -> int:
    import caraka_verse_table as vt

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export")
    export.add_argument("--table", type=Path, required=True)
    export.add_argument("--out", type=Path, required=True)
    export.add_argument("--size", type=int, default=20)
    export.add_argument("--seed", type=int, default=20261212)
    imp = sub.add_parser("import")
    imp.add_argument("--table", type=Path, required=True)
    imp.add_argument("--csv", type=Path, required=True)
    imp.add_argument("--log", type=Path, required=True)
    args = parser.parse_args(argv)
    rows = vt.read_table(args.table)
    if args.command == "export":
        args.out.write_text(export_csv(rows, args.size, args.seed), encoding="utf-8")
        print(f"wrote {args.size} rows to {args.out}")
    else:
        print(json.dumps(import_csv(args.csv.read_text(encoding="utf-8"), rows, args.log), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
