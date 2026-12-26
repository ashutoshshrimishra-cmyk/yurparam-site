#!/usr/bin/env python3
"""Verses of the three openly licensed texts in Devanagari, for the OCR reader's verse matching and word list.

  python3 rag/classical_ingest.py --output-dir /tmp/cls
  python3 tools/ocr/build_verses.py /tmp/cls/classical_passages.jsonl assets/ocr/verses.json

Only sources whose licence lane is "cleared" in rag/classical_sources.json reach the input file. The output is an
adaptation of CC BY-SA 3.0 texts and is under the same licence; the credits are inside the file.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rag"))
import text_normalize as tn  # noqa: E402

WORKS = {"sarit_carakasamhita": 0, "sarit_astangahrdayasamhita": 1}
NAMES = ["Carakasaṃhitā", "Aṣṭāṅgahṛdayasaṃhitā", "Suśrutasaṃhitā"]


def devanagari(text, work):
    if work == 1:  # the edition marks compounds with hyphens; printed books do not
        text = re.sub(r"(?<=\w)-(?=\w)", "", text).replace("'-", "'").replace("-", "")
    if work == 0:  # 'abhyaṅga: the elided vowel is written after the avagraha
        text = re.sub(r"'a(?=[^\W\d_])", "'", text).replace("//", " || ").replace("/", " | ")
    text = re.sub(r"[^\w\s'|.,;:?!()\-\u0300-\u036f]", " ", text)
    text = tn.iast_to_deva(text)
    text = re.sub(r"[A-Za-zÀ-ɏḀ-ỿ]+", " ", text)
    text = re.sub(r"॥\s*[०-९]+\s*॥", "॥", text)
    return re.sub(r"\s+", " ", text).strip()


def main(source, target):
    rows, credit = [], {}
    with open(source, encoding="utf-8") as lines:
        for line in lines:
            passage = json.loads(line)
            origin = passage["source"]
            work = WORKS.get(origin["source_id"], 2)
            credit.setdefault(work, origin["attribution"])
            text = devanagari(passage["text"], work)
            if len(text) < 12 or not passage["citable_as_verse"]:
                continue
            rows.append([work, passage["display_reference"]["label"], text])
    out = {
        "licence": "CC BY-SA 3.0, https://creativecommons.org/licenses/by-sa/3.0/",
        "changes": "Transliterated from IAST to Devanagari; hyphens, notes and editorial marks removed.",
        "works": [{"name": name, "credit": credit.get(i, "")} for i, name in enumerate(NAMES)],
        "verses": rows,
    }
    Path(target).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(rows), "verses,", Path(target).stat().st_size, "bytes")


if __name__ == "__main__":
    main(*sys.argv[1:3])
