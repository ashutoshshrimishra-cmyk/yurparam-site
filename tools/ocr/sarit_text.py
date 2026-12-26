#!/usr/bin/env python3
"""Plain Devanagari text of the openly licensed SARIT files, one .txt per work.

  python3 tools/ocr/sarit_text.py /path/to/SARIT-corpus /path/to/output

A file is left out when its header has no CC BY-SA mark, when the header has a non-commercial remark, or when it is
not in Sanskrit.
"""

import glob
import html
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rag"))
import text_normalize as tn
from multiprocessing import Pool

SKIP = {
    "00-sarit-tei-header-template",
    "saritcorpus",
    "mahabharata-devanagari",
    "tulasidasa-ramayanasatika",
    "dudhadasa-ramasvamedhabhasa",
    "hajarilala-srisivavivahakavitavali",
    "pyarelala-ragabinoda",
    "giridharadasa-bharatibhusana",
    "nivajakavi-sakuntala-upakhyana",
    "bandimocana",
    "diksita-jivanacaritra",
}


def one(f):
    n = os.path.basename(f)[:-4]
    s = open(f, encoding="utf8").read()
    head, _, body = s.partition("</teiHeader>")
    if (
        n in SKIP
        or "creativecommons.org/licenses/by-sa" not in head.lower()
        or re.search(r"not for commercial|non-?commercial", head, re.I)
    ):
        return n, 0
    body = re.sub(r"<(note|head|bibl|foreign|app|listApp|figure)\b.*?</\1>", " ", body, flags=re.S)
    body = re.sub(r"<lb[^>]*break=\"no\"[^>]*>", "", body)
    body = re.sub(r"</?(?:seg|hi|c|supplied|corr|unclear|persName|name|title|q|quote|term|w)\b[^>]*>", "", body)
    body = html.unescape(re.sub(r"<[^>]+>", "\n", body))
    out = []
    for row in body.split("\n"):
        row = re.sub(r"\s+", " ", row).strip()
        if len(row) < 15:
            continue
        dn = len(re.findall(r"[\u0900-\u097f]", row))
        if dn < len(row) * 0.5:
            if not re.search(r"[āīūṛṃḥṣśṇṭḍñ]", row) or re.search(r"[fwxzqFWXZ]", row):
                continue
            row = re.sub(r"(?<=\w)-(?=\w)", "", row.replace("’", "'"))
            row = row.replace("//", " || ").replace("/", " | ")
            row = re.sub(r"[^\w\s'|.,;:?!()\-]", " ", row)
            row = tn.iast_to_deva(row.lower())
        row = re.sub(r"[^\u0900-\u097f\s.,;:?!()\-]", " ", row)
        row = re.sub(r"\s+", " ", row).strip()
        if len(row) > 12:
            out.append(row)
    open(os.path.join(sys.argv[2], n + ".txt"), "w", encoding="utf8").write("\n".join(out))
    return n, sum(map(len, out))


if __name__ == "__main__":
    os.makedirs(sys.argv[2], exist_ok=True)
    with Pool(2) as p:
        R = p.map(one, sorted(glob.glob(os.path.join(sys.argv[1], "*.xml"))), chunksize=1)
    print(sum(x[1] for x in R), "letters;", [x[0] for x in R if not x[1]])
