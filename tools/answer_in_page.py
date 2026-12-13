#!/usr/bin/env python3
"""Show the search answer in the page, in place of the hardcoded cards (no popup).

On search, the tab panels with sample text are hidden and one answer panel appears in
their place inside the main workspace; the loading fill (if present) runs in that panel.
"← Back" restores the page. The existing ask code is not edited: the dialog's
showModal/close are redirected to the panel. Run from the repo root:

    python3 tools/answer_in_page.py            # apply
    python3 tools/answer_in_page.py --undo     # remove again

A backup is written to assets/explore.js.bak first. Running it twice changes nothing.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

TARGET = Path("assets/explore.js")
START = "// ap-inline: start"
END = "// ap-inline: end"
LOADING = "// ap-loading:"

BLOCK = """// ap-inline: start (answer in the page instead of a popup)
(() => {
  const dlg = document.getElementById("askAnswerDialog");
  const content = document.getElementById("askAnswerContent");
  const workspace = document.querySelector("main.workspace");
  if (!dlg || !content || !workspace) return;
  const style = document.createElement("style");
  style.textContent = `.ap-answer-panel{background:#fff;border:1px solid #dbe5e2;border-radius:14px;padding:22px 26px;margin:14px 0;min-height:240px;box-shadow:0 6px 18px rgba(15,61,54,.06)}
.ap-answer-panel[hidden]{display:none}
.ap-answer-top{display:flex;justify-content:flex-end;margin-bottom:6px}
.ap-answer-back{border:1px solid #cfe0dc;background:#f4faf8;color:#0f5f56;border-radius:8px;padding:6px 12px;font:inherit;font-size:14px;cursor:pointer}
.ap-answer-panel #askAnswerContent{font-size:17px;line-height:1.65;white-space:pre-wrap;color:#1f2d2b}
body.ap-answer-mode .workspace > .tab-panel,body.ap-answer-mode .workspace > .answer-tabs{display:none !important}`;
  document.head.appendChild(style);

  const panel = document.createElement("section");
  panel.className = "ap-answer-panel";
  panel.id = "apAnswerPanel";
  panel.setAttribute("aria-label", "Answer");
  panel.hidden = true;
  const top = document.createElement("div");
  top.className = "ap-answer-top";
  const back = document.createElement("button");
  back.type = "button";
  back.className = "ap-answer-back";
  back.textContent = "Back";
  top.appendChild(back);
  panel.appendChild(top);
  // Move the answer parts out of the dialog; existing code keeps writing to the same elements.
  for (const id of ["askAnswerQuestion", "askAnswerProgress", "askAnswerContent"]) {
    const element = document.getElementById(id);
    if (element) panel.appendChild(element);
  }
  const disclaimer = dlg.querySelector(".ask-answer-disclaimer");
  if (disclaimer) panel.appendChild(disclaimer);
  const tabs = workspace.querySelector(".answer-tabs");
  (tabs || workspace.firstElementChild)?.after(panel);
  if (!tabs) workspace.prepend(panel);

  const open = () => {
    document.body.classList.add("ap-answer-mode");
    panel.hidden = false;
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const close = () => {
    panel.hidden = true;
    document.body.classList.remove("ap-answer-mode");
  };
  dlg.showModal = open;
  dlg.show = open;
  dlg.close = close;
  back.addEventListener("click", close);
})();
// ap-inline: end
"""


def main(argv: list[str]) -> int:
    if not TARGET.exists():
        print(f"{TARGET} not found: run this from the repo root (yurparam-site)")
        return 1
    source = TARGET.read_text(encoding="utf-8")
    shutil.copyfile(TARGET, TARGET.with_suffix(".js.bak"))
    if START in source:
        before, _, rest = source.partition(START)
        before = before[: before.rfind("\n") + 1] if "\n" in before else before
        source = before + rest.partition(END)[2].lstrip("\n")
        if "--undo" in argv:
            TARGET.write_text(source, encoding="utf-8")
            print("popup wapas (jawab page mein nahi)")
            return 0
    elif "--undo" in argv:
        print("pehle se nahi laga")
        return 0
    position = source.find(LOADING)
    if position != -1:  # keep the loading block last, so restore_ap_loading.py can still replace it
        cut = source.rfind("\n", 0, position) + 1
        source = source[:cut] + BLOCK + source[cut:]
    else:
        source = source.rstrip() + "\n\n" + BLOCK
    TARGET.write_text(source, encoding="utf-8")
    print("jawab ab page mein aayega (popup nahi)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
