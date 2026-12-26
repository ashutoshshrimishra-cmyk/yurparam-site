/* PDF in the chat: attach -> the text is read (OCR, Sanskrit included) -> ready prompts, one at a time, with "Next
   prompt" to skip -> Send answers from the PDF's own text. The PDF stays attached for follow-ups until × is pressed.
   explore.js asks window.anvPdf for the text; nothing here writes an answer. */
(function () {
  "use strict";
  var MAX = 4 * 1024 * 1024, PART = 1000, PARTS = 3;
  var pdf = null;         // { name, text, parts, terms }
  var reading = null;     // AbortController while the PDF is being read
  var at = 0;
  function $(id) { return document.getElementById(id); }

  function setInput(value) {
    var ta = $("drawerChatInput");
    if (!ta) return;
    ta.value = value;
    ta.style.height = "auto";
    ta.style.height = Math.min(ta.scrollHeight, 140) + "px";
  }

  // The prompts are questions for the reader to send, not instructions to the OCR. A term is named only if it was read.
  function prompts(terms) {
    var list = [
      "Explain this text in simple words, line by line.",
      "इस पाठ का अर्थ सरल हिंदी में समझाइए।",
      "What are the main Ayurvedic terms in this text, and what does each one mean?",
      "Which dosha, dhatu, agni or srotas does this text speak about?"
    ];
    terms.slice(0, 2).forEach(function (term) { list.push("What do modern studies say about " + term + "?"); });
    list.push("What does this text leave unanswered that a study could test?");
    return list;
  }

  function split(text) {
    var out = [], now = "";
    text.split(/\n+/).forEach(function (line) {
      line = line.trim();
      while (line.length > PART) { if (now) { out.push(now); now = ""; } out.push(line.slice(0, PART)); line = line.slice(PART); }
      if (now && now.length + line.length + 1 > PART) { out.push(now); now = ""; }
      if (line) now = now ? now + "\n" + line : line;
    });
    if (now) out.push(now);
    return out;
  }

  function paint() {
    var chip = $("anv-pdfchip"), skip = $("anv-skip");
    if (chip) {
      chip.hidden = !pdf && !reading;
      $("anv-pdfname").textContent = reading ? "Reading " + reading.name + "…" : pdf ? pdf.name + " · attached" : "";
    }
    if (skip) {
      skip.hidden = !pdf;
      if (pdf) skip.textContent = "Next prompt " + (at + 1) + "/" + pdf.prompts.length;
    }
  }
  function offer(index) {
    if (!pdf) return;
    at = index % pdf.prompts.length;
    setInput(pdf.prompts[at]);
    paint();
  }
  function forget() {
    if (reading) reading.stop.abort();
    if (pdf && pdf.prompts.indexOf($("drawerChatInput").value) !== -1) setInput("");
    pdf = null; reading = null;
    paint();
  }

  async function read(file) {
    var say = window.anvChat;
    var head = new Uint8Array(await file.slice(0, 5).arrayBuffer());
    if (String.fromCharCode.apply(null, head) !== "%PDF-") { say.note("That file is not a PDF."); return; }
    if (file.size > MAX) { say.note("The PDF must be 4 MB or smaller. Send only the pages you need."); return; }
    forget();
    var job = { name: file.name, stop: new AbortController() };
    reading = job;
    paint();
    var body = new FormData();
    body.set("file", file);
    body.set("template_id", "t1");
    try {
      var response = await fetch("/api/upload", { method: "POST", body: body, signal: job.stop.signal });
      var payload = await response.json().catch(function () { return {}; });
      if (reading !== job) return;
      reading = null;
      // The last block of the OCR reply is search queries, not text from the page.
      var text = String(payload.transcript || "").replace(/\n*QUERIES:[\s\S]*$/i, "").trim();
      if (!response.ok || !text) {
        paint();
        say.note(payload.error || (response.ok ? "No text could be read in this PDF." : "The PDF took too long to read. Try fewer pages."));
        return;
      }
      var terms = (Array.isArray(payload.search_terms) ? payload.search_terms : []).filter(function (t) { return typeof t === "string" && t.trim(); }).slice(0, 8);
      pdf = { name: file.name, text: text, parts: split(text), terms: terms, prompts: prompts(terms) };
      say.pdfRead(pdf.name, text);
      offer(0);
    } catch (error) {
      if (reading === job) { reading = null; paint(); }
      if (error && error.name === "AbortError") return;
      say.note("The PDF could not be read. Check the connection and attach it again.");
    }
  }

  window.anvPdf = {
    busy: function () { return Boolean(reading); },
    current: function () { return pdf; },
    // The words to search for: the ones read in the PDF, with what the reader typed when it is not a ready prompt.
    searchText: function (question) {
      var own = pdf.prompts.indexOf(question) === -1 ? question : "";
      var named = pdf.terms.filter(function (t) { return question.indexOf(t) !== -1; });
      return ((own ? own + " " : "") + (named.length ? named : pdf.terms.slice(0, 3)).join(" ")).trim().slice(0, 300) || question;
    },
    // The parts of the PDF nearest to the question, in page order, shaped like the other passages.
    passages: function (question) {
      var words = question.toLowerCase().match(/[\p{L}\p{M}]{4,}/gu) || [];
      return pdf.parts.map(function (text, i) {
        var low = text.toLowerCase();
        return { i: i, text: text, hits: words.filter(function (w) { return low.indexOf(w) !== -1; }).length };
      }).sort(function (a, b) { return b.hits - a.hits || a.i - b.i; }).slice(0, PARTS)
        .sort(function (a, b) { return a.i - b.i; })
        .map(function (p) { return { work: pdf.name, reference: "part " + (p.i + 1), text: p.text, pdf: true }; });
    }
  };

  $("anv-clip").addEventListener("click", function () { $("uploadFile").click(); });
  $("uploadFile").addEventListener("change", function () {
    var file = this.files && this.files[0];
    this.value = "";
    if (file) read(file);
  });
  $("anv-skip").addEventListener("click", function () { offer(at + 1); $("drawerChatInput").focus(); });
  $("anv-pdfclose").addEventListener("click", forget);
})();
