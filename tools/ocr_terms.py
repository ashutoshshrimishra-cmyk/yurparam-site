#!/usr/bin/env python3
"""Pick IAST search terms out of OCR text. Reads stdin, one term per line.
Nothing is corrected here; the terms only help retrieval."""
import io
import re
import sys

DEVA = re.compile(r"[\u0900-\u097F]{4,}")
LATIN = re.compile(r"[A-Za-zāīūṛṝḷḹṃḥṭḍṇśṣñṅĀĪŪṚṂḤṬḌṆŚṢÑṄ]{4,}")
MARK = re.compile(r"[āīūṛṝḷḹṃḥṭḍṇśṣñṅĀĪŪṚṂḤṬḌṆŚṢÑṄ]")

def main():
    text = io.open(sys.argv[1], encoding='utf-8').read() if len(sys.argv) > 1 else sys.stdin.read()
    terms, seen = [], set()

    def add(t):
        t = t.strip()
        if not (4 <= len(t) <= 20):
            return
        k = t.lower()
        if k not in seen:
            seen.add(k)
            terms.append(t)

    words = DEVA.findall(text)
    if words:
        try:
            from vidyut.lipi import Scheme, transliterate
        except Exception:
            return
        for w in sorted(words, key=len, reverse=True):
            add(transliterate(w, Scheme.Devanagari, Scheme.Iast))
            if len(terms) >= 8:
                break
    else:
        for w in sorted((x for x in LATIN.findall(text) if MARK.search(x)), key=len, reverse=True):
            add(w)
            if len(terms) >= 8:
                break

    for t in terms[:8]:
        print(t)

main()
