"""ANVESHA reviewer agreement (component 4), revised.

Adds second-reviewer columns to a review CSV (existing columns and row order
are never changed) and computes percent agreement and unweighted Cohen's
kappa over rows where BOTH reviewers have given a label.

Revision note: the first version compared the "reviewer" column, which in
the lexicon review template holds the reviewer's NAME, not the label. The
label column is "decision" (y / n / partial). Defaults now point at the
label columns, and every column name can be set on the command line.
For ordinal ratings such as relevance 0 to 3, weighted kappa is the better
choice; this script does not compute it.

Stdlib only. No model, no GPU.
"""

import argparse
import csv


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        return rows, list(reader.fieldnames or [])


def write_rows(path, rows, fieldnames):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def ensure_columns(rows, fieldnames, cols):
    added = [c for c in cols if c not in fieldnames]
    fieldnames = list(fieldnames) + added
    for r in rows:
        for c in added:
            r[c] = r.get(c, "")
    return rows, fieldnames, added


def cohens_kappa(a, b):
    """Unweighted Cohen's kappa. None if undefined (empty, or one label only)."""
    if len(a) != len(b) or not a:
        return None
    n = len(a)
    labels = sorted(set(a) | set(b))
    po = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n
    pe = sum((a.count(lab) / n) * (b.count(lab) / n) for lab in labels)
    if pe == 1.0:
        return None
    return (po - pe) / (1.0 - pe)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_in")
    ap.add_argument("--out", help="write the column-extended CSV here (new file)")
    ap.add_argument("--primary", default="decision",
                    help="column with the first reviewer's LABEL")
    ap.add_argument("--second", default="second_decision",
                    help="column with the second reviewer's LABEL")
    ap.add_argument("--second-name", default="second_reviewer")
    ap.add_argument("--second-date", default="second_date")
    args = ap.parse_args()

    rows, fieldnames = read_rows(args.csv_in)
    if args.primary not in fieldnames:
        raise SystemExit(f"column {args.primary!r} not found; columns: {fieldnames}")
    rows, fieldnames, added = ensure_columns(
        rows, fieldnames, [args.second, args.second_name, args.second_date])

    result = {"file": args.csv_in, "columns_added": added, "rows": len(rows)}
    pairs = [(r[args.primary].strip().casefold(), r[args.second].strip().casefold())
             for r in rows
             if r.get(args.primary, "").strip() and r.get(args.second, "").strip()]
    if not pairs:
        result.update(status="cannot_compute_yet", n_labelled_pairs=0,
                      percent_agreement=None, cohens_kappa=None,
                      reason="no row has both reviewers' labels")
    else:
        a = [p[0] for p in pairs]
        b = [p[1] for p in pairs]
        kappa = cohens_kappa(a, b)
        result.update(
            status="computed", n_labelled_pairs=len(pairs),
            percent_agreement=round(sum(x == y for x, y in zip(a, b, strict=True)) / len(pairs), 4),
            cohens_kappa=None if kappa is None else round(kappa, 4))
        if kappa is None:
            result["kappa_note"] = "undefined: only one label value was used"
        if len(pairs) < 30:
            result["small_sample_note"] = ("fewer than 30 labelled pairs; kappa is "
                                           "unstable and must not support a claim")
    if args.out:
        write_rows(args.out, rows, fieldnames)
        result["written_to"] = args.out
    print(result)


if __name__ == "__main__":
    main()
