#!/usr/bin/env python3
"""Word list for the OCR reader: words that occur in the openly licensed SARIT texts, most used first.

  git clone --depth 1 https://github.com/sarit/SARIT-corpus /tmp/sarit
  python3 tools/ocr/sarit_text.py /tmp/sarit /tmp/sarit_text
  python3 tools/ocr/build_words.py /tmp/sarit_text assets/ocr/words.txt

Words are stored in the reader's own spelling key (core.js keyOf): nasals before a consonant and a final m are one sign.
The file has two blocks, split by an empty line: words seen four times or more, then the rest.
"""

import collections
import re
import sys
from pathlib import Path

MEDICAL = ("cakra", "siddhayoga", "rasa", "arunadatta", "astanga", "susruta", "bhela", "kalyana", "ayurveda", "caraka")
NASAL = re.compile("[ङञणनम]्(?=[कखगघचछजझटठडढतथदधपफबभ])|म्(?![क-ह])|ँ")
BROKEN = re.compile("^[ँ-ः़ा-्]|[ा-ौ]{2}|[ंः][ा-्]|[अ-औ][ा-्]|[ा-ौ]्")


def key(word):
    return re.sub(r"र्([क-ह])्\1", r"र्\1", NASAL.sub("ं", word))


def main(folder, target, size=230000):
    seen, medical = collections.Counter(), collections.Counter()
    for path in Path(folder).glob("*.txt"):
        if path.stem == "bana-kadambari":  # its words are cut in the e-text
            continue
        weight = any(name in path.stem for name in MEDICAL)
        for word in re.findall("[ँ-ॣ]+", path.read_text(encoding="utf-8").replace("ऽ", "")):
            if 1 < len(word) < 40 and not BROKEN.search(word):
                k = key(word)
                seen[k] += 1
                medical[k] += weight
    keep = [w for w, n in seen.items() if n >= 3 or medical[w] >= 2 or (n >= 2 and medical[w])]
    keep.sort(key=lambda w: (-seen[w] - 2 * medical[w], w))
    keep = keep[: int(size)]
    often = sorted(w for w in keep if seen[w] >= 4)
    rest = sorted(w for w in keep if seen[w] < 4)
    Path(target).write_text("\n".join(often) + "\n\n" + "\n".join(rest) + "\n", encoding="utf-8")
    print(len(often), "+", len(rest), "words,", Path(target).stat().st_size, "bytes")


if __name__ == "__main__":
    main(*sys.argv[1:4])
