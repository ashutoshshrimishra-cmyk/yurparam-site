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

  runButton?.addEventListener("click", async () => {
    const file = fileInput.files?.[0];
    if (!file || !promptBox.value.trim()) return;
    runButton.disabled = true;
    status.textContent = "Reading the PDF…";
    output.textContent = "";
    const body = new FormData();
    body.set("file", file);
    body.set("template_id", selected);
    body.set("prompt", promptBox.value);
    body.set("keywords", keywords.value);
    try {
      const response = await fetch("/api/upload", { method: "POST", body });
      const payload = await response.json();
      if (!response.ok) {
        status.textContent = payload.error || "The upload could not be read."; output.textContent = status.textContent;
        return;
      }
      const uncertain = (payload.sanskrit?.words || []).filter((item) => item.status === "uncertain").map((item) => item.word);
      const analysis = payload.sanskrit || {};
      const lines = [
        payload.transcript || "",
        "",
        `${analysis.recognised_count ?? 0} of ${analysis.total_count ?? 0} words recognised.`
      ];
      const missing = (analysis.source_status || [])
        .filter((source) => source.status !== "loaded")
        .map((source) => source.detail ? `${source.name} (${source.detail})` : source.name);
      if (missing.length) lines.push("Lexicon missing or unavailable: " + missing.join("; "));
      else if (analysis.missing_lexicons?.length) lines.push("Lexicon missing or unavailable: " + analysis.missing_lexicons.join(", "));
      if (uncertain.length) lines.push("Uncertain words (not corrected): " + uncertain.join(", "));
      else if (analysis.note) lines.push(analysis.note);
      if (analysis.attribution_line) lines.push(analysis.attribution_line);
      if (payload.queries?.length) lines.push("", "Queries sent to the research engine:", ...payload.queries.map((query) => "• " + query));
      for (const result of payload.research?.results || []) {
        lines.push("", "Query: " + result.query, result.answer || "(no answer text)");
      }
      if (payload.research && payload.research.ran === false) lines.push("", "Research engine is not configured on this server, so the queries were not run.");
      output.textContent = lines.filter((line) => line !== undefined).join("\n");
      status.textContent = analysis.lexicon_loaded
        ? `Done. ${analysis.recognised_count ?? 0} of ${analysis.total_count ?? 0} words recognised.`
        : "OCR complete. Lexicon unavailable; words were not marked uncertain.";
    } catch (error) {
      console.error(error);
      status.textContent = "The upload could not be read."; output.textContent = status.textContent;
    } finally {
      runButton.disabled = false;
    }
  });
})();
