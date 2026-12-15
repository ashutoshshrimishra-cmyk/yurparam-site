(function () {
  const openButton = document.getElementById("uploadOpen");
  const panel = document.getElementById("uploadPanel");
  const fileInput = document.getElementById("uploadFile");
  const templateList = document.getElementById("uploadTemplates");
  const editor = document.getElementById("uploadEditor");
  const promptBox = document.getElementById("uploadPrompt");
  const keywords = document.getElementById("uploadKeywords");
  const runButton = document.getElementById("uploadRun");
  const status = document.getElementById("uploadStatus");
  const output = document.getElementById("uploadOutput");
  if (!panel || !fileInput) return;

  let templates = [];
  let selected = "";

  openButton?.addEventListener("click", () => {
    panel.hidden = false;
    openButton.setAttribute("aria-expanded", "true");
  });

  fileInput.addEventListener("change", async () => {
    output.textContent = "Reading the PDF... this can take up to a minute.";
    const file = fileInput.files?.[0];
    if (!file) return;
    const header = new Uint8Array(await file.slice(0, 5).arrayBuffer());
    const pdf = header.length >= 5 && header[0] === 0x25 && header[1] === 0x50 && header[2] === 0x44 && header[3] === 0x46 && header[4] === 0x2d;
    if (!pdf) {
      status.textContent = "That file is not a PDF.";
      editor.hidden = true;
      return;
    }
    if (file.size > 4 * 1024 * 1024) {
      status.textContent = "The PDF must be 4 MB or smaller.";
      editor.hidden = true;
      return;
    }
    status.textContent = "Choose a template. You can edit every word before running.";
    if (!templates.length) {
      const response = await fetch("/api/upload");
      let payload = {};
      try { const rawText = await response.text(); payload = rawText ? JSON.parse(rawText) : {}; } catch (e) { payload = {}; }
      if (!response.ok && !payload.error) payload.error = "Server error " + response.status + (response.status >= 502 && response.status <= 504 ? " (server timed out or crashed; the PDF may be too big or too slow)" : "") + ".";
      templates = payload.templates || [];
      templateList.replaceChildren();
      for (const item of templates) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "upload-template";
        button.textContent = item.title;
        button.addEventListener("click", () => {
          selected = item.id;
          promptBox.value = item.text;
          editor.hidden = false;
        });
        templateList.append(button);
      }
    }
    templateList.hidden = false;
  });

  function anvBusy(on) {
  var e = document.getElementById("anvBusy");
  if (!e) {
    var st = document.createElement("style");
    st.textContent = "@keyframes anvspin{to{transform:rotate(360deg)}}#anvBusy{position:fixed;right:16px;bottom:80px;z-index:99999;background:#0f6b5c;color:#fff;padding:10px 14px;border-radius:12px;font:13px system-ui;display:none;align-items:center;gap:10px;box-shadow:0 4px 14px rgba(0,0,0,.25)}#anvBusy i{width:16px;height:16px;border:2px solid #fff;border-top-color:transparent;border-radius:50%;animation:anvspin .8s linear infinite}";
    document.head.appendChild(st);
    e = document.createElement("div"); e.id = "anvBusy";
    e.innerHTML = "<i></i><span>Reading the PDF…</span>";
    document.body.appendChild(e);
  }
  e.style.display = on ? "flex" : "none";
}
runButton?.addEventListener("click", async () => {
    const file = fileInput.files?.[0];
    if (!file || !promptBox.value.trim()) return;
    runButton.disabled = true; anvBusy(true);
    status.textContent = "Reading the PDF…";
    output.textContent = "";
    const body = new FormData();
    body.set("file", file);
    body.set("template_id", selected);
    body.set("prompt", promptBox.value);
    body.set("keywords", keywords.value);
    const done = (detail) => document.dispatchEvent(new CustomEvent("anv-ocr", { detail }));
    try {
      const response = await fetch("/api/upload", { method: "POST", body });
      let payload = {};
      try { const raw = await response.text(); payload = raw ? JSON.parse(raw) : {}; } catch (e) { payload = {}; }
      if (!response.ok) {
        const msg = payload.error || ("Server error " + response.status + (response.status >= 502 && response.status <= 504 ? " (timed out; the PDF may be too slow to read)" : ""));
        status.textContent = msg;
        done({ ok: false, error: msg });
        return;
      }
      status.textContent = "";
      done({
        ok: true,
        text: String(payload.transcript || ""),
        searchTerms: Array.isArray(payload.search_terms) ? payload.search_terms : []
      });
    } catch (error) {
      console.error(error);
      status.textContent = "The PDF could not be read.";
      done({ ok: false, error: status.textContent });
    } finally {
      runButton.disabled = false; anvBusy(false);
    }
  });
})();
