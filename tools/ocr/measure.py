#!/usr/bin/env python3
"""Letters wrong per 100, measured on the OCR page itself: Chromium opens /ocr and reads each picture.

  python3 tools/ocr/measure.py assets/ocr/anv.traineddata.gz pages.json result.json

pages.json: [[group, picture, file with the right text], ...]. CDN is a folder with node_modules of tesseract.js@5.1.1,
tesseract.js-core@5.1.1 and pdfjs-dist@3.11.174, for machines that cannot reach jsDelivr.
"""

import subprocess
import time
import os
import re
import json
import sys
import base64
import unicodedata
import statistics as st
from playwright.sync_api import sync_playwright
from rapidfuzz.distance import Levenshtein as Lv


def let(s):
    s = unicodedata.normalize("NFC", re.sub(r"<[^>]+>", "", s))
    return "".join(c for c in s if "\u0900" <= c <= "\u0963" or "\u0970" <= c <= "\u097f")


srv = subprocess.Popen(
    ["node", "server.js"],
    cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."),
    env={**os.environ, "PORT": "5202", "GEMINI_API_KEY": ""},
    stdout=subprocess.DEVNULL,
)
time.sleep(1.5)
R = os.environ.get("CDN", "/tmp/cdn") + "/node_modules/"


def cdn(r):
    f = R + re.sub(r"^((?:@[^/]+/)?[^/@]+)@[^/]+", r"\1", r.request.url.split("/npm/")[1].split("?")[0])
    r.fulfill(path=f, headers={"access-control-allow-origin": "*"})


try:
    with sync_playwright() as p:
        c = p.chromium.launch().new_context()
        c.route("https://cdn.jsdelivr.net/**", cdn)
        c.route("**/fonts.g*/**", lambda r: r.abort())
        c.route("**/anv.traineddata.gz", lambda r: r.fulfill(path=sys.argv[1]))
        g = c.new_page()
        g.set_default_timeout(180000)
        g.goto("http://localhost:5202/ocr")
        out = []
        for s, i, t in json.load(open(sys.argv[2])):
            t0 = time.time()
            r = g.evaluate(
                """async b=>{const p=await anvOcr.readPage(await anvOcr.picture(await (await fetch('data:image/jpeg;base64,'+b)).blob()));return {text:anvOcr.pageText(p),turn:p.turn,w:p.w,h:p.h,found:p.found.map(f=>f.ref+' '+f.same)}}""",
                base64.b64encode(open(i, "rb").read()).decode(),
            )
            G = let(open(t, encoding="utf8", errors="ignore").read())
            out.append(
                [s, i, len(G), Lv.distance(G, let(r["text"])), round(time.time() - t0, 1), r["turn"], r["found"]]
            )
finally:
    srv.terminate()


def row(q):
    return f"{100 * sum(x[3] for x in q) / sum(x[2] for x in q):.1f}"


for n, q in (("scans", [x for x in out if x[0] != "clean"]), ("clean", [x for x in out if x[0] == "clean"])):
    if q:
        print(
            n,
            len(q),
            "pages",
            row(q),
            "median",
            round(st.median(100 * x[3] / x[2] for x in q), 1),
            "| seconds per page",
            round(st.median(x[4] for x in q), 1),
            "|",
            " ".join(b + ":" + row([x for x in q if x[0] == b]) for b in sorted({x[0] for x in q})),
        )
json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False)
