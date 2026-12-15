#!/usr/bin/env python3
"""Check OCR'd Sanskrit text against Vidyut (MIT): split sandhi, look up each word.

Nothing is corrected silently. Words that are not found are marked "uncertain"
so a human can look at them. This is a screening aid, not a measure of accuracy.

Usage:
  python3 tools/sanskrit_check.py page.txt
  python3 tools/sanskrit_check.py page.txt --json out.json
  cat page.txt | python3 tools/sanskrit_check.py -
Data dir: $VIDYUT_DATA, else ~/vidyut-data
"""
import argparse
import json
import os
import re
import sys

DEFAULT_DATA = os.environ.get("VIDYUT_DATA", os.path.expanduser("~/vidyut-data"))
# Devanagari danda, double danda, digits and punctuation are not words.
PUNCT = re.compile("[\u0964\u0965\u0970\u0971\u200c\u200d0-9]+|[^\\w\u0900-\u097F]+")
WORD = re.compile(r"[ऀ-ॿ]+|[A-Za-z]+")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def load(data_dir):
    try:
        from vidyut.cheda import Chedaka
        from vidyut.kosha import Kosha
        from vidyut.lipi import Scheme, transliterate
    except ImportError:
        sys.exit("vidyut is not installed. Run: pip install vidyut")
    if not os.path.isdir(os.path.join(data_dir, "kosha")):
        sys.exit(
            f"No Vidyut data in {data_dir}.\n"
            "Run: python3 -c \"import vidyut; vidyut.download_data('%s')\"" % data_dir
        )
    return Kosha(os.path.join(data_dir, "kosha")), Chedaka(data_dir), transliterate, Scheme


def check_line(line, kosha, chedaka, tr, Scheme):
    """Split one line's sandhi, then look each piece up. Returns (tokens, known, total)."""
    clean = PUNCT.sub(" ", line)
    # Only Devanagari words are checked. Latin words (English, IAST) are left alone.
    words = [w for w in WORD.findall(clean) if DEVANAGARI.search(w)]
    if not words:
        return [], 0, 0
    slp_line = " ".join(tr(w, Scheme.Devanagari, Scheme.Slp1) for w in words)
    pieces = [slp_line]
    try:
        split = [t.text for t in chedaka.run(slp_line)]
        if split:
            pieces = split
    except Exception:
        pieces = slp_line.split()

    out = []
    for p in pieces:
        try:
            entries = kosha.get(p)
        except Exception:
            entries = []
        out.append({
            "slp": p,
            "deva": tr(p, Scheme.Slp1, Scheme.Devanagari),
            "senses": len(entries),
            "status": "known" if entries else "uncertain",
        })
    known = sum(1 for t in out if t["status"] == "known")
    return out, known, len(out)


def main():
    ap = argparse.ArgumentParser(description="Screen OCR'd Sanskrit with Vidyut")
    ap.add_argument("file", help="text file, or - for stdin")
    ap.add_argument("--data", default=DEFAULT_DATA, help="Vidyut data directory")
    ap.add_argument("--json", dest="json_out", help="also write a JSON report here")
    ap.add_argument("--quiet", action="store_true", help="only print the summary")
    args = ap.parse_args()

    text = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()
    kosha, chedaka, tr, Scheme = load(args.data)

    report, known_all, total_all = [], 0, 0
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        tokens, known, total = check_line(line, kosha, chedaka, tr, Scheme)
        if not total:
            continue
        known_all += known
        total_all += total
        report.append({"line": n, "text": line, "tokens": tokens})
        if not args.quiet:
            print(f"{n:4}  {line.strip()}")
            marked = " ".join(
                t["deva"] if t["status"] == "known" else "[?" + t["deva"] + "]" for t in tokens
            )
            print(f"      {marked}")
            bad = [t["deva"] for t in tokens if t["status"] == "uncertain"]
            if bad:
                print(f"      uncertain: {', '.join(bad)}")

    pct = (100.0 * known_all / total_all) if total_all else 0.0
    print(f"\n{known_all} of {total_all} words recognised ({pct:.1f}%). "
          f"{total_all - known_all} marked uncertain for a human to check.")
    print("Screening aid only. Not an accuracy figure. Lexicon: Vidyut (MIT).")
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"recognised": known_all, "total": total_all, "lines": report},
                      f, ensure_ascii=False, indent=1)
        print(f"JSON written to {args.json_out}")


if __name__ == "__main__":
    main()
