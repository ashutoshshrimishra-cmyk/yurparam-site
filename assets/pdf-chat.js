/* PDF in the chat: attach -> the text is read (OCR, Sanskrit included) -> its terms and printed references are taken out
   -> ready prompts, one at a time, with "Next prompt" to skip. The PDF is where the search starts, not the answer: each
   prompt runs its own searches on what was read, and explore.js answers from the verses and studies they find.
   The PDF stays attached for follow-ups until × is pressed. */
(function () {
  "use strict";
  var MAX = 4 * 1024 * 1024, PART = 1000, PARTS = 1;
  var CDN = "https://cdn.jsdelivr.net/npm/", OCR_PAGES = 5;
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

  // Sanskrit in IAST -> the spelling papers use: āmavāta -> amavata, kuṣṭha -> kushtha, cikitsā -> chikitsa.
  function plain(term) {
    return term.toLowerCase().normalize("NFC").replace(/[śṣ]/g, "sh").replace(/ch/g, "chh").replace(/c(?!h)/g, "ch").replace(/ṛ/g, "ri")
      .normalize("NFD").replace(/\p{M}/gu, "").trim();
  }

  // Works named in the page. Only the name as printed is looked for; the chapter or verse is never guessed.
  var WORKS = [
    ["Mādhavanidāna", /माधवनिदान|m[āa]dhava\s*-?nid[āa]na/i], ["Carakasaṃhitā", /चरक|\bch?araka/i],
    ["Suśrutasaṃhitā", /सुश्रुत|su[śs]h?ruta/i], ["Aṣṭāṅgahṛdaya", /अष्टा(?:ङ्ग|ंग)\s*हृदय|a[ṣs]h?[ṭt][āa][ṅn]ga\s*h[ṛr]i?daya/i],
    ["Aṣṭāṅgasaṃgraha", /अष्टा(?:ङ्ग|ंग)\s*सं?ङ?्?ग्रह|a[ṣs]h?[ṭt][āa][ṅn]ga\s*sa[ṃmṅn]graha/i], ["Bhāvaprakāśa", /भावप्रकाश|bh[āa]va\s*prak[āa][śs]h?a/i],
    ["Śārṅgadharasaṃhitā", /शार्ङ्गधर|शारंगधर|[śs]h?[āa]r[ṅn]gadhara/i]
  ];
  function printedReferences(text) {
    var out = [];
    WORKS.forEach(function (w) { if (w[1].test(text)) out.push({ label: w[0] }); });
    var verses = (text.match(/॥\s*[०-९0-9]{1,3}\s*॥/g) || []).map(function (v) { return v.replace(/[॥\s]/g, "").replace(/[०-९]/g, function (d) { return "०१२३४५६७८९".indexOf(d); }); });
    if (verses.length) out.push({ label: "numbers printed at the end of lines: " + verses.filter(function (v, i) { return verses.indexOf(v) === i; }).slice(0, 8).join(", ") });
    (text.match(/\b10\.\d{4,9}\/[^\s"<>]+/g) || []).slice(0, 5).forEach(function (doi) { doi = doi.replace(/[.,;)\]]+$/, ""); out.push({ label: "DOI " + doi, url: "https://doi.org/" + doi }); });
    (text.match(/PMID:?\s*\d{5,9}/gi) || []).slice(0, 5).forEach(function (m) { var id = m.replace(/\D/g, ""); out.push({ label: "PMID " + id, url: "https://pubmed.ncbi.nlm.nih.gov/" + id + "/" }); });
    return out;
  }
  // A term is what is searched: names of works, chapters and very short words are not terms.
  function topicTerms(list, text) {
    var out = [], seen = {};
    list.forEach(function (raw) {
      var iast = raw.trim(), key = plain(iast).replace(/(m|h)$/, "");
      if (key.length < 4 || seen[key] || WORKS.some(function (w) { return w[1].test(iast); }) || /nid[āa]na|sth[āa]na$|adhy[āa]ya|sa[ṃm]hit[āa]/i.test(iast) && !/^[śs]/i.test(iast)) return;
      seen[key] = true;
      out.push({ iast: iast, plain: plain(iast) });
    });
    if (!out.length && window.anvPersonal) {
      var t = window.anvPersonal.topic(text);
      if (t) out.push({ iast: t.label.replace(/\s*\(.*/, ""), plain: t.label.replace(/\s*\(.*/, "").toLowerCase() });
    }
    return out.slice(0, 5);
  }

  // Each prompt has a kind, and the kind decides what is searched.
  function prompts(terms) {
    var list = [
      { kind: "explain", text: "Explain this text in simple words, line by line." },
      { kind: "explain", text: "इस पाठ का अर्थ सरल हिंदी में समझाइए।" },
      { kind: "terms", text: "What are the main Ayurvedic terms in this text, and what does each one mean?" },
      { kind: "modern", text: "What do modern studies say about the subject of this text?" },
      { kind: "gaps", text: "Which research gaps does this text open, and what could a study test?" }
    ];
    if (terms[0]) list.splice(3, 0, { kind: "texts", text: "What do other classical texts say about " + terms[0].iast + "?" });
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
      chip.classList.toggle("is-reading", Boolean(reading));
      $("anv-pdfname").textContent = reading ? (reading.step || "Reading") + " " + reading.name + "…" : pdf ? pdf.name + " · attached" : "";
    }
    if (skip) {
      skip.hidden = !pdf;
      if (pdf) skip.textContent = "Next prompt " + (at + 1) + "/" + pdf.prompts.length;
    }
  }
  function offer(index) {
    if (!pdf) return;
    at = index % pdf.prompts.length;
    setInput(pdf.prompts[at].text);
    paint();
  }
  function forget() {
    if (reading) reading.stop.abort();
    if (pdf && pdf.prompts.some(function (p) { return p.text === $("drawerChatInput").value; })) setInput("");
    pdf = null; reading = null;
    paint();
  }

  function script(src) {
    return new Promise(function (done, fail) {
      var el = document.createElement("script");
      el.src = src; el.onload = done; el.onerror = function () { el.remove(); fail(new Error("not loaded: " + src)); };
      document.head.appendChild(el);
    });
  }
  function step(job, words) { if (reading === job) { job.step = words; paint(); } }
  function live(job) { if (reading !== job) { var e = new Error("stopped"); e.name = "AbortError"; throw e; } }

  async function openPdf(file) {
    if (!window.pdfjsLib) await script(CDN + "pdfjs-dist@3.11.174/legacy/build/pdf.min.js");
    window.pdfjsLib.GlobalWorkerOptions.workerSrc = CDN + "pdfjs-dist@3.11.174/legacy/build/pdf.worker.min.js";
    return window.pdfjsLib.getDocument({ data: await file.arrayBuffer() }).promise;
  }
  // The text already inside a typed PDF. A scan has none.
  async function typedText(doc, job) {
    var out = [];
    for (var n = 1; n <= Math.min(doc.numPages, 40); n++) {
      live(job);
      var content = await (await doc.getPage(n)).getTextContent();
      out.push(content.items.map(function (it) { return it.str + (it.hasEOL ? "\n" : ""); }).join(""));
    }
    return out.join("\n").replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim();
  }
  async function serverText(file, job) {
    var body = new FormData();
    body.set("file", file);
    body.set("template_id", "t1");
    var response = await fetch("/api/upload", { method: "POST", body: body, signal: job.stop.signal });
    var payload = await response.json().catch(function () { return {}; });
    // The last block of the OCR reply is search queries, not text from the page.
    var text = String(payload.transcript || "").replace(/\n*QUERIES:[\s\S]*$/i, "").trim();
    if (!response.ok || !text) throw new Error("server OCR: " + (payload.reason || response.status));
    return { text: text, terms: Array.isArray(payload.search_terms) ? payload.search_terms : [] };
  }
  // Sanskrit and English OCR on the reader's own device, for when the server's OCR does not answer.
  async function deviceText(doc, job) {
    step(job, "Getting ready to read");
    if (!window.Tesseract) await script(CDN + "tesseract.js@5.1.1/dist/tesseract.min.js");
    var worker = await window.Tesseract.createWorker(["san", "eng"], 1, { workerPath: CDN + "tesseract.js@5.1.1/dist/worker.min.js", corePath: CDN + "tesseract.js-core@5.1.1" });
    try {
      var pages = Math.min(doc.numPages, OCR_PAGES), out = [];
      for (var n = 1; n <= pages; n++) {
        live(job);
        step(job, "Page " + n + " of " + pages + ":");
        var page = await doc.getPage(n), view = page.getViewport({ scale: 1 });
        view = page.getViewport({ scale: Math.min(3, 2000 / view.width) });
        var canvas = document.createElement("canvas");
        canvas.width = view.width; canvas.height = view.height;
        await page.render({ canvasContext: canvas.getContext("2d"), viewport: view }).promise;
        out.push((await worker.recognize(canvas)).data.text);
        canvas.width = 0;
      }
      if (doc.numPages > pages) out.push("[Only the first " + pages + " of " + doc.numPages + " pages were read.]");
      return out.join("\n").trim();
    } finally { worker.terminate(); }
  }
  async function termsOf(text, job) {
    try {
      var response = await fetch("/api/upload", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text.slice(0, 60000) }), signal: job.stop.signal });
      return response.ok ? (await response.json()).search_terms || [] : [];
    } catch (error) { live(job); return []; }
  }

  async function read(file) {
    var say = window.anvChat;
    var head = new Uint8Array(await file.slice(0, 5).arrayBuffer());
    if (String.fromCharCode.apply(null, head) !== "%PDF-") { say.note("That file is not a PDF."); return; }
    if (file.size > MAX) { say.note("The PDF must be 4 MB or smaller. Send only the pages you need."); return; }
    forget();
    var job = { name: file.name, stop: new AbortController(), step: "Reading" };
    reading = job;
    paint();
    try {
      var doc = null, typed = "", got = null;
      try { doc = await openPdf(file); typed = await typedText(doc, job); }
      catch (error) { live(job); console.warn("The PDF did not open here", error); }
      live(job);
      // Typed English text is exact as it is. Typed Devanagari often comes out with broken letters, so OCR goes first there.
      var letters = (typed.match(/\p{L}/gu) || []).length, nagari = (typed.match(/[\u0900-\u097f]/g) || []).length;
      if (letters > 200 && nagari < letters * 0.2) got = { text: typed };
      if (!got) {
        try { got = await serverText(file, job); }
        catch (error) { live(job); console.warn("Reading on this device instead", error); }
      }
      if (!got && letters > 200) got = { text: typed };
      if (!got && doc) { var own = await deviceText(doc, job); if ((own.match(/\p{L}/gu) || []).length > 20) got = { text: own, device: true }; }
      live(job);
      if (!got) { reading = null; paint(); say.note("No text could be read in this PDF. If it is a photo or a scan, try a clearer one."); return; }
      var names = got.terms && got.terms.length ? got.terms : await termsOf(got.text, job);
      live(job);
      var terms = topicTerms(names.filter(function (t) { return typeof t === "string"; }), got.text);
      reading = null;
      pdf = { name: file.name, text: got.text, parts: split(got.text), terms: terms, refs: printedReferences(got.text), device: Boolean(got.device), prompts: prompts(terms) };
      say.pdfRead(pdf);
      // What the reader typed while waiting is kept, and sent if they already pressed Send.
      var waiting = $("drawerChatInput").value.trim();
      if (job.send && waiting) { paint(); say.ask(waiting); }
      else if (waiting) paint();
      else offer(0);
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (reading === job) { reading = null; paint(); }
      console.error("PDF reading failed", error);
      say.note("The PDF could not be read. Check the connection and attach it again.");
    }
  }

  window.anvPdf = {
    busy: function () { return Boolean(reading); },
    sendWhenRead: function () { if (reading) reading.send = true; },
    current: function () { return pdf; },
    // The searches for a question: [{ term, q }]. "gaps" looks at each term on its own, so each can become a direction.
    searches: function (question) {
      var ready = pdf.prompts.filter(function (p) { return p.text === question; })[0], t = pdf.terms;
      var both = function (x) { return x.plain === x.iast ? x.plain : x.plain + " (" + x.iast + ")"; };
      // Nothing in the page is a topic to search: the question is about the page itself.
      if (!t.length && (ready || question.split(/\s+/).length < 5)) return [];
      if (!ready || !t.length) {
        var low = plain(question), named = t.filter(function (x) { return low.indexOf(x.plain) !== -1; })[0];
        // A typed question that names nothing from the page is about the page's first term.
        return [{ term: named || t[0] || null, q: (named || !t.length || question.split(/\s+/).length > 6 ? question : question + " " + t[0].plain).slice(0, 300) }];
      }
      if (ready.kind === "explain") return t.slice(0, 2).map(function (x) { return { term: x, q: "What does Ayurveda say about " + both(x) + "?" }; });
      if (ready.kind === "texts") return [{ term: t[0], q: "What do Caraka and Sushruta say about " + both(t[0]) + "?" }].concat(t[1] ? [{ term: t[1], q: "What does Ayurveda say about " + both(t[1]) + "?" }] : []);
      if (ready.kind === "terms") return t.slice(0, 3).map(function (x) { return { term: x, q: "What is " + both(x) + "?" }; });
      if (ready.kind === "modern") return t.slice(0, 3).map(function (x) { return { term: x, q: "Modern studies on " + x.plain }; });
      return t.slice(0, 4).map(function (x) { return { term: x, q: "Research on " + both(x) }; });
    },
    // The parts of the PDF nearest to the question, in page order, shaped like the other passages.
    passages: function (question) {
      var words = question.toLowerCase().match(/[\p{L}\p{M}]{4,}/gu) || [];
      return pdf.parts.map(function (text, i) {
        var low = text.toLowerCase();
        return { i: i, text: text, hits: words.filter(function (w) { return low.indexOf(w) !== -1; }).length };
      }).sort(function (a, b) { return b.hits - a.hits || a.i - b.i; }).slice(0, pdf.terms.length ? PARTS : 3)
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
