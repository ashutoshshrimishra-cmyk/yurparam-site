#!/usr/bin/env python3
"""Restore the box-fill loading effect in assets/explore.js.

Removes any earlier "// ap-loading:" block (including the full-screen layer) and appends
the Gradio-style fill + "Thinking… 2.3s" timer. Run from the repo root:

    python3 tools/restore_ap_loading.py            # fill + full-width centre strip
    python3 tools/restore_ap_loading.py --no-strip # fill inside the normal popup box

A backup is written to assets/explore.js.bak first.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

TARGET = Path("assets/explore.js")
MARKER = "// ap-loading:"

BASE_CSS = """.ap-loading{position:relative;min-height:130px}
.ap-loading::after{content:attr(data-wait);position:absolute;inset:0;padding:8px 12px;text-align:right;font-size:13px;color:#475569;border:1px solid #e2e8f0;border-radius:8px;background:#fff linear-gradient(#ccebe5,#ccebe5) left/0 100% no-repeat;animation:ap-fill 25s cubic-bezier(.1,.7,.3,1) forwards}
@keyframes ap-fill{to{background-size:95% 100%}}
#askAnswerQuestion,#askAnswerProgress{display:none !important}
dialog:has(#askAnswerContent) header > :not(button){visibility:hidden}
#askAnswerContent.ap-loading ~ *, *:has(~ #askAnswerContent.ap-loading){display:none !important}"""

STRIP_CSS = """
dialog:has(#askAnswerContent){width:100vw !important;max-width:100vw !important;margin:auto 0 !important;padding:0 !important;border:0 !important;border-radius:0 !important;box-shadow:0 0 18px rgba(0,0,0,.12) !important}
dialog:has(#askAnswerContent)::backdrop{background:transparent !important;backdrop-filter:none !important}
#askAnswerContent.ap-loading{min-height:90px;margin:0 !important}
#askAnswerContent.ap-loading::after{border-radius:0;border-width:1px 0}"""

BLOCK = """
// ap-loading: Gradio-style fill and timer while the answer is coming
(() => {
  const box = document.getElementById("askAnswerContent");
  if (!box) return;
  const style = document.createElement("style");
  style.textContent = `__CSS__`;
  document.head.appendChild(style);
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    if ((init?.method || "").toUpperCase() !== "POST") return realFetch(input, init);
    const start = Date.now();
    const tick = () => (box.dataset.wait = `Thinking… ${((Date.now() - start) / 1000).toFixed(1)}s`);
    tick();
    box.classList.add("ap-loading");
    const timer = setInterval(tick, 100);
    try { return await realFetch(input, init); }
    finally { clearInterval(timer); box.classList.remove("ap-loading"); }
  };
})();
"""


def main(argv: list[str]) -> int:
    if not TARGET.exists():
        print(f"{TARGET} not found: run this from the repo root (yurparam-site)")
        return 1
    source = TARGET.read_text(encoding="utf-8")
    shutil.copyfile(TARGET, TARGET.with_suffix(".js.bak"))
    position = source.find(MARKER)
    if position != -1:
        source = source[: source.rfind("\n", 0, position) + 1].rstrip() + "\n"
    css = BASE_CSS + ("" if "--no-strip" in argv else STRIP_CSS)
    TARGET.write_text(source + BLOCK.replace("__CSS__", css), encoding="utf-8")
    print("purana effect wapas aa gaya" + (" (bina patti)" if "--no-strip" in argv else " (beech wali patti ke saath)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
