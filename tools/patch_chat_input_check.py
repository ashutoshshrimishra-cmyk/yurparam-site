#!/usr/bin/env python3
"""Stop keyboard-mash input (e.g. "fcdfcsd") before it reaches the model.

The clinical model answered "fcdfcsd" with its emergency template ("These can be serious
symptoms… call 112"). Text in Latin script with no vowel in any word of 3+ letters is not
a question; the proxy now answers it directly and the model is not called (no GPU quota
used). Devanagari input is never blocked. Run from the repo root:

    python3 tools/patch_chat_input_check.py

A backup is written to api/chat.mjs.bak first. Running it twice changes nothing.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

TARGET = Path("api/chat.mjs")
ANCHOR = "    let config;"
CHECK = """    // apGibberish: Latin text without a vowel in any 3+ letter word is not a question.
    const apWords = question.toLowerCase().match(/[a-z]{3,}/g) || [];
    if (!/[\\u0900-\\u097F]/.test(question) && apWords.length && !apWords.some((w) => /[aeiouy]/.test(w))) {
      send(res, 200, { answer: "I could not understand that. Please ask a question about Ayurveda, for example: What is Dinacharya?" });
      return;
    }

"""


def main() -> int:
    if not TARGET.exists():
        print(f"{TARGET} not found: run this from the repo root (yurparam-site)")
        return 1
    source = TARGET.read_text(encoding="utf-8")
    if "apGibberish" in source:
        print("pehle se laga hai")
        return 0
    if ANCHOR not in source:
        print("'let config;' line nahi mili; file ka woh hissa bhejiye")
        return 1
    shutil.copyfile(TARGET, TARGET.with_suffix(".mjs.bak"))
    TARGET.write_text(source.replace(ANCHOR, CHECK + ANCHOR, 1), encoding="utf-8")
    print("bekaar input ka check lag gaya")
    return 0


if __name__ == "__main__":
    sys.exit(main())
