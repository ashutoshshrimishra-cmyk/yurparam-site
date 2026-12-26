#!/usr/bin/env python3
"""Devanagari fonts of @fontsource (npm, all SIL OFL 1.1) -> ttf/ for make_lines.py. Run in the work folder."""

import glob
import os
from fontTools.ttLib import TTFont

os.makedirs("ttf", exist_ok=True)
for f in glob.glob("fonts/node_modules/@fontsource/*/files/*-devanagari-[47]00-normal.woff2"):
    t = TTFont(f)
    t.flavor = None
    n = os.path.basename(f)[:-6]
    for r in t["name"].names:
        if r.nameID in (1, 16):
            r.string = n
        if r.nameID in (2, 17):
            r.string = "Regular"
        if r.nameID == 4:
            r.string = n
        if r.nameID == 6:
            r.string = n.replace(" ", "")
    t.save(f"ttf/{n}.ttf")
print(len(os.listdir("ttf")))
