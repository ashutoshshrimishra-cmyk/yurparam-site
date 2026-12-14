"""Second-review sample with control (decoy) items. Agreement design only; the metric is unchanged.

    python second_review_sample.py build --lexicon <lexicon dir> --source-id <id> \
        --out-csv <sample.csv> --key <private key.json> [--decoy-share 0.2] [--seed N]
    python second_review_sample.py score --csv <filled sample.csv> --key <private key.json> \
        --clean-out <real rows.csv>

build
  * (a) every lexicon entry of the source that is still "proposed" (category "term" by default);
  * (b) decoy pairs, about ``--decoy-share`` of the sample: a term from (a) paired with a keyword
    of the same source that belongs to a different concept AND a different group, and that no
    lexicon entry (any source, any status) already pairs with that term;
  * rows are shuffled; every row looks the same (opaque sample_id, empty note, same relation);
  * the key (which rows are decoys) goes to a separate private file: never in the CSV folder,
    never inside the repository;
  * a short instruction file tells the reviewer that control items exist, not which.

score
  * counts, per reviewer column, how many decoys were accepted (y), marked partial, rejected (n)
    or left blank;
  * writes the real rows only (decoys removed, sample_id replaced by entry_id) for
    reviewer_agreement.py and for ``lexicon.py import-review``.

Nothing here writes to the lexicon. Decoys are never lexicon entries, and ``lexicon.py
import-review`` refuses a file that still has a sample_id column. Stdlib only.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import random
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "anvesha-second-review-key/1"
COLUMNS = ["sample_id", "term", "target_term", "relation", "decision", "reviewer", "date", "note",
           "second_decision", "second_reviewer", "second_date"]
REVIEWER_COLUMNS = [("decision", "reviewer"), ("second_decision", "second_reviewer")]
INSTRUCTIONS = (
    "Second review sample\n\n"
    "Label every row in the decision column: y (keep as a search keyword), n (reject) or partial.\n"
    "Write your name in the reviewer column and the date (YYYY-MM-DD) in the date column.\n"
    "A second reviewer uses second_decision, second_reviewer and second_date.\n\n"
    "This sample contains some control items. Which rows are control items is not disclosed.\n"
    "Judge every row on its own merits.\n"
)


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_entries(lexicon_dir):
    with open(Path(lexicon_dir) / "lexicon.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def group_of(entry):
    match = re.search(r"group:([^;|]+)", entry.get("note") or "")
    return match.group(1).strip() if match else None


def _key(text):
    return str(text).strip().casefold()


def _sample_id(seed, term, target):
    return "s" + hashlib.sha256(f"{seed}\x1f{_key(term)}\x1f{_key(target)}".encode("utf-8")).hexdigest()[:12]


def check_key_path(key, out_csv):
    key, out_csv = Path(key).resolve(), Path(out_csv).resolve()
    if key.parent == out_csv.parent:
        raise ValueError("the key must not be in the same folder as the review CSV")
    if key.is_relative_to(ROOT):
        raise ValueError(f"the key must be outside the repository ({ROOT})")


def build_sample(entries, source_id, decoy_share=0.2, seed=20261215, category="term"):
    """Return (rows, key_items). Pure function: reads entries, writes nothing."""
    if not 0 < decoy_share < 1:
        raise ValueError("decoy_share must be between 0 and 1")
    real = [e for e in entries if e.get("source_id") == source_id and e.get("status") == "proposed"
            and e.get("category", "term") == category]
    if not real:
        raise ValueError(f"no proposed {category!r} entries for source {source_id!r}")
    existing = {(_key(e["term"]), _key(e["target_term"])) for e in entries}
    concepts, groups = {}, {}
    for e in entries:
        for text in (e["term"], e["target_term"]):
            concepts.setdefault(_key(text), set()).add(e["concept_id"])
        if e.get("source_id") == source_id and group_of(e):
            for text in (e["term"], e["target_term"]):
                groups.setdefault(_key(text), set()).add(group_of(e))
    terms = sorted({e["term"] for e in real}, key=_key)
    keywords = sorted({e["target_term"] for e in entries if e.get("source_id") == source_id
                       and e.get("category", "term") == category}, key=_key)
    candidates = [
        (term, keyword) for term in terms for keyword in keywords
        if (_key(term), _key(keyword)) not in existing
        and not (concepts.get(_key(term), set()) & concepts.get(_key(keyword), set()))
        and not (groups.get(_key(term), set()) & groups.get(_key(keyword), set()))
    ]
    n_decoys = max(1, round(len(real) * decoy_share / (1 - decoy_share)))
    rng = random.Random(seed)
    rng.shuffle(candidates)
    per_term = max(1, math.ceil(n_decoys / len(terms)))
    used_terms, used_keywords, decoys = {}, set(), []
    for term, keyword in candidates:
        if len(decoys) == n_decoys:
            break
        if used_terms.get(term, 0) >= per_term or _key(keyword) in used_keywords:
            continue
        used_terms[term] = used_terms.get(term, 0) + 1
        used_keywords.add(_key(keyword))
        decoys.append((term, keyword))
    if len(decoys) < n_decoys:
        raise ValueError(f"only {len(decoys)} unrelated decoy pairs available, {n_decoys} needed")
    relations = sorted({e["relation"] for e in real})
    decoy_relation = max(relations, key=lambda r: sum(1 for e in real if e["relation"] == r))
    blank = {c: "" for c in COLUMNS}
    rows, key_items = [], []
    for e in real:
        sid = _sample_id(seed, e["term"], e["target_term"])
        rows.append({**blank, "sample_id": sid, "term": e["term"], "target_term": e["target_term"], "relation": e["relation"]})
        key_items.append({"sample_id": sid, "kind": "real", "entry_id": e["id"], "term": e["term"], "target_term": e["target_term"]})
    for term, keyword in decoys:
        sid = _sample_id(seed, term, keyword)
        rows.append({**blank, "sample_id": sid, "term": term, "target_term": keyword, "relation": decoy_relation})
        key_items.append({"sample_id": sid, "kind": "decoy", "entry_id": None, "term": term, "target_term": keyword})
    rng.shuffle(rows)
    if len({r["sample_id"] for r in rows}) != len(rows):
        raise ValueError("sample_id collision; choose another seed")
    return rows, key_items


def write_csv(path, rows, fieldnames):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def cmd_build(args):
    check_key_path(args.key, args.out_csv)
    if args.seed is None:
        args.seed = secrets.randbits(32)   # not in the code or the CSV, so sample_ids cannot be recomputed
    entries = read_entries(args.lexicon)
    lexicon_sha = sha256_file(Path(args.lexicon) / "lexicon.jsonl")
    rows, key_items = build_sample(entries, args.source_id, args.decoy_share, args.seed, args.category)
    Path(args.out_csv).parent.mkdir(parents=True, exist_ok=True)
    write_csv(args.out_csv, rows, COLUMNS)
    Path(args.out_csv).with_name(Path(args.out_csv).stem + "_INSTRUCTIONS.txt").write_text(INSTRUCTIONS, encoding="utf-8")
    n_decoys = sum(1 for k in key_items if k["kind"] == "decoy")
    key = {"schema": SCHEMA, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "seed": args.seed, "source_id": args.source_id, "category": args.category,
           "lexicon_sha256": lexicon_sha, "csv": str(Path(args.out_csv).resolve()), "csv_sha256": sha256_file(args.out_csv),
           "n_rows": len(rows), "n_real": len(rows) - n_decoys, "n_decoys": n_decoys,
           "decoy_share_actual": round(n_decoys / len(rows), 4), "items": key_items}
    Path(args.key).parent.mkdir(parents=True, exist_ok=True)
    Path(args.key).write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(args.key, 0o600)
    if sha256_file(Path(args.lexicon) / "lexicon.jsonl") != lexicon_sha:
        raise RuntimeError("lexicon.jsonl changed during the build")   # defensive: nothing here writes it
    summary = {k: key[k] for k in ("n_rows", "n_real", "n_decoys", "decoy_share_actual", "lexicon_sha256")}
    print(json.dumps({"csv": args.out_csv, "key": args.key, **summary}, indent=1))
    return 0


def score(rows, key):
    items = {item["sample_id"]: item for item in key["items"]}
    ids = [r.get("sample_id", "") for r in rows]
    if set(ids) != set(items) or len(ids) != len(items):
        raise ValueError("the CSV rows do not match the key (sample_id set differs)")
    report = {}
    for label_col, name_col in REVIEWER_COLUMNS:
        counts = {"accepted_y": 0, "partial": 0, "rejected_n": 0, "blank": 0}
        names = set()
        for row in rows:
            if items[row["sample_id"]]["kind"] != "decoy":
                continue
            value = (row.get(label_col) or "").strip().casefold()
            counts[{"y": "accepted_y", "partial": "partial", "n": "rejected_n"}.get(value, "blank")] += 1
            if (row.get(name_col) or "").strip():
                names.add(row[name_col].strip())
        report[label_col] = {"reviewers": sorted(names), "decoys": key["n_decoys"], **counts}
    clean = []
    for row in rows:
        item = items[row["sample_id"]]
        if item["kind"] == "real":
            out = {"entry_id": item["entry_id"], **{c: row.get(c, "") for c in COLUMNS if c != "sample_id"}}
            clean.append(out)
    return report, clean


def load_key(path):
    key = json.loads(Path(path).read_text(encoding="utf-8"))
    if key.get("schema") != SCHEMA:
        raise ValueError(f"{path}: not a second-review key ({key.get('schema')!r})")
    return key


def cmd_score(args):
    key = load_key(args.key)
    with open(args.csv, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    report, clean = score(rows, key)
    write_csv(args.clean_out, clean, ["entry_id"] + [c for c in COLUMNS if c != "sample_id"])
    print(json.dumps({"decoy_results": report, "real_rows_written": len(clean), "clean_out": args.clean_out,
                      "note": "Decoys are removed from the clean file; they are never lexicon entries."}, indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--lexicon", required=True)
    b.add_argument("--source-id", required=True)
    b.add_argument("--out-csv", required=True)
    b.add_argument("--key", required=True)
    b.add_argument("--decoy-share", type=float, default=0.2)
    b.add_argument("--seed", type=int, default=None,
                   help="default: a random seed, recorded only in the private key")
    b.add_argument("--category", default="term")
    s = sub.add_parser("score")
    s.add_argument("--csv", required=True)
    s.add_argument("--key", required=True)
    s.add_argument("--clean-out", required=True)
    args = ap.parse_args(argv)
    try:
        return cmd_build(args) if args.command == "build" else cmd_score(args)
    except ValueError as error:
        ap.exit(2, f"error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
