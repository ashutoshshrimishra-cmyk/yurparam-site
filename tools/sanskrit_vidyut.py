#!/usr/bin/env python3
"""Screen OCR'd Sanskrit: split sandhi, look words up, and suggest readings.

Nothing is corrected automatically. The tool only marks words worth a human
look and, where it can, offers a reading that the dictionary accepts.

Two signals are used, as the OCR literature recommends:
  1. dictionary  - the word (after sandhi splitting) is not in the lexicon
  2. engine      - a second OCR pass read the word differently

A word that only fails the dictionary is reported as "not in the lexicon",
not as an error: long Sanskrit compounds are often absent from any lexicon.

  python3 tools/sanskrit_vidyut.py page.txt
  python3 tools/sanskrit_vidyut.py page.txt --second page_other.txt
  python3 tools/sanskrit_vidyut.py page.txt --json report.json

Data dir: $VIDYUT_DATA, else ~/vidyut-data
Pairs file: --pairs, else tools/cpair_devanagari.tsv next to this script
"""
import argparse
import json
import os
import re
import sys

DEFAULT_DATA = os.environ.get("VIDYUT_DATA", os.path.expanduser("~/vidyut-data"))
DEFAULT_PAIRS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cpair_devanagari.tsv")
PUNCT = re.compile("[\u0964\u0965\u0970\u0971\u200c\u200d0-9]+|[^\\w\u0900-\u097F\u0100-\u1EFF]+")
WORD = re.compile("[\u0900-\u097F]+|[A-Za-z\u0100-\u1EFF]+")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# IAST uses Latin letters plus these marked ones
IAST_MARKS = re.compile("[\u0100-\u1EFF]")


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


def load_pairs(path):
    pairs = []
    if not path or not os.path.isfile(path):
        return pairs
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#") or "\t" not in line:
                continue
            wrong, right = line.split("\t", 1)
            if wrong and right:
                pairs.append((wrong, right.strip()))
    return pairs


def words_of(line):
    """Words worth checking, and which script the line is in.

    Devanagari lines are checked as they are. Latin lines are checked only
    when they carry IAST marks, so ordinary English is left alone.
    """
    found = WORD.findall(PUNCT.sub(" ", line))
    deva = [w for w in found if DEVANAGARI.search(w)]
    if deva:
        return deva, "deva"
    latin = [w for w in found if w.isalpha()]
    if latin and any(IAST_MARKS.search(w) for w in latin):
        return latin, "iast"
    return [], "none"


class Checker:
    def __init__(self, data_dir, pairs_path):
        self.kosha, self.chedaka, self.tr, self.Scheme = load(data_dir)
        self.pairs = load_pairs(pairs_path)
        self.cache = {}

    def variants(self, word):
        """Spellings to try: a final anusvara or visarga often stands for -m or -s."""
        out = [word]
        if word.endswith("\u0902"):
            out.append(word[:-1] + "\u092e\u094d")
        if "\u0902" in word:
            out.append(word.replace("\u0902", "\u092e\u094d"))
        if word.endswith("\u1e43"):
            out.append(word[:-1] + "m")
        if word.endswith("\u1e25"):
            out.append(word[:-1] + "s")
        return out

    def known(self, deva, script="deva"):
        key = (deva, script)
        if key in self.cache:
            return self.cache[key]
        ok = False
        src = self.Scheme.Iast if script == "iast" else self.Scheme.Devanagari
        for form in self.variants(deva):
            try:
                slp = self.tr(form, src, self.Scheme.Slp1)
                if len(self.kosha.get(slp)) > 0:
                    ok = True
                    break
            except Exception:
                pass
        self.cache[key] = ok
        return ok

    def split_known(self, words, script="deva"):
        """Sandhi-split a whole line, then look each piece up."""
        src = self.Scheme.Iast if script == "iast" else self.Scheme.Devanagari
        try:
            slp_line = " ".join(self.tr(w, src, self.Scheme.Slp1) for w in words)
            pieces = [t.text for t in self.chedaka.run(slp_line)]
        except Exception:
            return None
        out = []
        for p in pieces:
            try:
                found = len(self.kosha.get(p)) > 0
            except Exception:
                found = False
            out.append((self.tr(p, self.Scheme.Slp1, src), found))
        return out

    def suggest(self, word, script="deva"):
        """Readings the dictionary accepts, from the confusion pairs."""
        if script != "deva":
            return []
        seen, out = set(), []
        for wrong, right in self.pairs:
            if wrong in word:
                cand = word.replace(wrong, right)
                if cand != word and cand not in seen:
                    seen.add(cand)
                    if self.known(cand):
                        out.append(cand)
        return out


def check(text, second_text, checker):
    lines, totals = [], {"words": 0, "engine": 0, "lexicon": 0, "suggested": 0}
    second_lines = (second_text or "").splitlines()
    for n, line in enumerate(text.splitlines()):
        words, script = words_of(line)
        if not words:
            continue
        other = words_of(second_lines[n])[0] if n < len(second_lines) else []
        aligned = other if len(other) == len(words) else None
        split = checker.split_known(words, script)
        split_ok = {w for w, found in (split or []) if found}
        toks = []
        for i, w in enumerate(words):
            totals["words"] += 1
            disagree = bool(aligned) and aligned[i] != w
            in_lex = checker.known(w, script) or w in split_ok or (
                split is not None and all(found for _, found in split)
            )
            sugg = checker.suggest(w, script) if (disagree or not in_lex) else []
            if disagree:
                totals["engine"] += 1
            if not in_lex:
                totals["lexicon"] += 1
            if sugg:
                totals["suggested"] += 1
            toks.append({
                "word": w,
                "engine_disagrees": disagree,
                "other_engine": aligned[i] if disagree else None,
                "in_lexicon": in_lex,
                "suggestions": sugg,
                "flag": "check" if (disagree or sugg) else ("compound?" if not in_lex else "ok"),
            })
        lines.append({"line": n + 1, "script": script, "text": line, "tokens": toks})
    return {"lines": lines, "totals": totals}


def main():
    ap = argparse.ArgumentParser(description="Screen OCR'd Sanskrit with Vidyut")
    ap.add_argument("file", help="text file, or - for stdin")
    ap.add_argument("--second", help="text from a second OCR pass, line for line")
    ap.add_argument("--pairs", default=DEFAULT_PAIRS, help="confusion pairs, CPair format")
    ap.add_argument("--data", default=DEFAULT_DATA, help="Vidyut data directory")
    ap.add_argument("--json", dest="json_out", help="also write a JSON report here")
    ap.add_argument("--quiet", action="store_true", help="only print the summary")
    args = ap.parse_args()

    text = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()
    second = open(args.second, encoding="utf-8").read() if args.second else None
    checker = Checker(args.data, args.pairs)
    rep = check(text, second, checker)

    if not args.quiet:
        for item in rep["lines"]:
            print(f'{item["line"]:4}  {item["text"].strip()}')
            marks = []
            for t in item["tokens"]:
                if t["flag"] == "check":
                    marks.append("[!" + t["word"] + "]")
                elif t["flag"] == "compound?":
                    marks.append("[?" + t["word"] + "]")
                else:
                    marks.append(t["word"])
            print("      " + " ".join(marks))
            for t in item["tokens"]:
                bits = []
                if t["engine_disagrees"]:
                    bits.append("second engine read " + t["other_engine"])
                if t["suggestions"]:
                    bits.append("try " + ", ".join(t["suggestions"]))
                if bits:
                    print(f'      {t["word"]}: ' + "; ".join(bits))

    tot = rep["totals"]
    print(f'\n{tot["words"]} words. {tot["engine"]} read differently by the second engine, '
          f'{tot["lexicon"]} not in the lexicon, {tot["suggested"]} have a suggested reading.')
    print("[!] worth checking   [?] not in the lexicon, may be a valid compound")
    print("Screening aid only. Not an accuracy figure. Nothing was corrected. Lexicon: Vidyut (MIT).")
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
        print("JSON written to " + args.json_out)


if __name__ == "__main__":
    main()
