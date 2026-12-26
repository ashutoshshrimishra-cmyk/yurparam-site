/* PDF in the chat: attach -> the ready OCR prompts (T1-T5, from /api/upload) stand in the box one at a time, "Skip" goes to
   the next, every word can be edited -> Send reads the PDF with that prompt (a small ring turns until it is done), shows
   what was read, and searches on it: each prompt has its own searches, and explore.js answers from the verses and studies
   they find. A question of the reader's own works the same way. The PDF stays attached until × is pressed.
   Scans the server cannot take are read here with the Sanskrit OCR engine (assets/ocr), and a page checked in /ocr can be
   handed to this chat as text. */
(function () {
  "use strict";
  var MAX = 4 * 1024 * 1024, PART = 1000, PARTS = 1;
  var CDN = "https://cdn.jsdelivr.net/npm/", OCR_PAGES = 5;
  var file = null;        // the attached PDF
  var pdf = null;         // what was read from it: { name, text, parts, terms, refs, queries }
  var templates = null;   // [{ id, title, text }]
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
  // ["Ca. Sū. 1.41, Carakasaṃhitā", "Ca. Sū. 1.42, Carakasaṃhitā"] -> ["Ca. Sū. 1.41-42, Carakasaṃhitā"]
  function runs(list) {
    var out = [];
    list.forEach(function (f) {
      var m = /^(.*\.)(\d+), (.+)$/.exec(f), last = out[out.length - 1];
      if (m && last && last.head === m[1] && last.work === m[3] && Number(m[2]) === last.to + 1) last.to++;
      else out.push(m ? { head: m[1], from: Number(m[2]), to: Number(m[2]), work: m[3] } : { text: f });
    });
    return out.map(function (r) { return { label: r.text || r.head + r.from + (r.to > r.from ? "-" + r.to : "") + ", " + r.work }; });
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

  // What each OCR prompt goes on to ask, and which searches it runs.
  var AFTER = {
    t1: { kind: "explain", ask: "Explain this text in simple words, line by line." },
    t2: { kind: "terms", ask: "Explain the Sanskrit words of this text, one by one." },
    t3: { kind: "terms", ask: "What are the main Ayurvedic terms in this text, and what does each one mean?" },
    t4: { kind: "gaps", ask: "Which research gaps does this text open, and what could a study test?" },
    t5: { kind: "texts", ask: "What do these verses say, and what do other classical texts say on the same subject?" }
  };
  async function loadTemplates() {
    if (templates) return templates;
    var response = await fetch("/api/upload");
    var list = response.ok ? (await response.json()).templates : null;
    if (Array.isArray(list) && list.length) templates = list.filter(function (t) { return AFTER[t.id]; });
    return templates || [];
  }
  // Which prompt is in the box: the ready one, or the ready one with some words changed.
  function chosen(value) {
    var start = function (t) { return t.replace(/\s+/g, " ").trim().slice(0, 60); };
    return (templates || []).filter(function (t) { return value.trim() === AFTER[t.id].ask || start(value) === start(t.text) || value.trim() === t.text.trim(); })[0] || null;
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
    chip.hidden = !file;
    chip.classList.toggle("is-reading", Boolean(reading));
    $("anv-pdfname").textContent = !file ? "" : reading ? (reading.step || "Reading") + " " + file.name + "…" : file.name + " · attached";
    skip.hidden = !file || Boolean(reading) || !templates || !templates.length;
    if (!skip.hidden) skip.textContent = "Skip " + (at + 1) + "/" + templates.length;
  }
  function offer(index) {
    if (!file || !templates || !templates.length) return;
    at = index % templates.length;
    setInput(file.ready ? AFTER[templates[at].id].ask : templates[at].text.replace("{{keywords}}", "(none)"));   // a page already read needs no OCR prompt
    $("drawerChatInput").scrollTop = 0;
    paint();
  }
  function forget() {
    if (reading) reading.stop.abort();
    if (chosen($("drawerChatInput").value)) setInput("");
    file = null; pdf = null; reading = null;
    paint();
  }
  async function attach(files) {
    var say = window.anvChat, next = files[0], photos = files.filter(function (f) { return /^image\//.test(f.type); });
    if (photos.length) next = { name: photos.length === 1 ? photos[0].name : photos.length + " photos", photos: photos };
    var head = photos.length ? null : new Uint8Array(await next.slice(0, 5).arrayBuffer());
    if (head && String.fromCharCode.apply(null, head) !== "%PDF-") { say.note("That file cannot be read. Attach a PDF, a JPG or a PNG."); return; }
    forget();
    file = next;
    paint();
    try { await loadTemplates(); } catch (error) { console.warn("The ready prompts did not load", error); }
    if (file !== next) return;
    if ($("drawerChatInput").value.trim()) paint(); else offer(0);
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
  async function serverText(file, job, template, prompt) {
    if (file.size > MAX) throw new Error("larger than the server takes");
    var body = new FormData();
    body.set("file", file);
    body.set("template_id", template);
    if (prompt) body.set("prompt", prompt);
    var response = await fetch("/api/upload", { method: "POST", body: body, signal: job.stop.signal });
    var payload = await response.json().catch(function () { return {}; });
    // The last block of the OCR reply is search queries, not text from the page.
    var whole = String(payload.transcript || ""), text = whole.replace(/\n*QUERIES:[\s\S]*$/i, "").trim();
    var queries = ((/QUERIES:([\s\S]*)$/i.exec(whole) || [])[1] || "").split("\n").map(function (q) { return q.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, "").trim(); }).filter(function (q) { return q.length > 3; }).slice(0, 5);
    if (!text) text = queries.join("\n");
    if (!response.ok || !text) throw new Error("server OCR: " + (payload.reason || response.status));
    return { text: text, queries: queries, terms: Array.isArray(payload.search_terms) ? payload.search_terms : [] };
  }
  async function engine() {
    if (!window.anvOcr) { await script("/assets/ocr/core.js?v=4"); await script("/assets/ocr/engine.js?v=4"); }
    if (!window.anvOcrView) await script("/assets/ocr/inchat.js?v=1");
    return window.anvOcr;
  }
  // Our own Sanskrit OCR on the reader's device: for photos, when the server's OCR does not answer, or when the PDF is too
  // large for it.
  async function deviceText(now, doc, job) {
    step(job, "Getting ready to read");
    var ocr = await engine(), count = now.photos ? now.photos.length : doc.numPages, pages = [];
    for (var n = 1; n <= Math.min(count, OCR_PAGES); n++) {
      live(job);
      step(job, "Page " + n + " of " + Math.min(count, OCR_PAGES) + ":");
      var page = await ocr.readPage(now.photos ? await ocr.picture(now.photos[n - 1]) : await ocr.pdfPage(doc, n));
      page.n = n; pages.push(page);
    }
    ocr.stop();
    return { pages: pages, count: count, device: true };
  }
  function textOf(pages) { return pages.map(function (p) { return window.anvOcr.pageText(p); }).join("\n").trim(); }
  function versesOf(pages) { var out = []; pages.forEach(function (p) { p.found.forEach(function (f) { out.push(f.ref + ", " + f.work); }); }); return runs(out); }
  async function termsOf(text, job) {
    try {
      var response = await fetch("/api/upload", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text.slice(0, 60000) }), signal: job.stop.signal });
      return response.ok ? (await response.json()).search_terms || [] : [];
    } catch (error) { live(job); return []; }
  }

  // Reads the attached PDF for one prompt (or, with none, for the reader's own question). Resolves to false when nothing
  // could be read; the reader has then been told.
  async function read(template, prompt) {
    var say = window.anvChat, now = file;
    if (pdf && (!template || pdf.template === template.id && pdf.prompt === prompt)) return true;
    var job = { stop: new AbortController(), step: "Reading" };
    reading = job;
    paint();
    try {
      var doc = null, typed = "", got = now.ready || null;
      if (now.photos) got = await deviceText(now, null, job);
      if (!got) try { doc = await openPdf(now); typed = await typedText(doc, job); }
      catch (error) { live(job); console.warn("The PDF did not open here", error); }
      live(job);
      // Typed English text is exact as it is. Typed Devanagari often comes out with broken letters, so OCR goes first there,
      // and a ready OCR prompt always goes to the OCR, since that is what it is written for.
      var letters = (typed.match(/\p{L}/gu) || []).length, nagari = (typed.match(/[\u0900-\u097f]/g) || []).length;
      if (!template && letters > 200 && nagari < letters * 0.2) got = { text: typed };
      if (!got) {
        try { got = await serverText(now, job, template ? template.id : "t1", template ? prompt : ""); }
        catch (error) { live(job); console.warn("Reading on this device instead", error); }
      }
      if (!got && letters > 200) got = { text: typed };
      if (!got && doc) got = await deviceText(now, doc, job);
      live(job);
      // Sanskrit that was typed or read by the server is checked too, so that doubtful words can be corrected in the chat.
      if (got && !got.pages && !now.ready && (got.text.match(/[\u0900-\u097f]/g) || []).length > 40) {
        step(job, "Checking the words of");
        try { got.pages = [await (await engine()).checkText(got.text)]; } catch (error) { console.warn("The words were not checked", error); }
        live(job);
      }
      if (got && got.pages) got.text = textOf(got.pages);
      if (!got || (got.text.match(/\p{L}/gu) || []).length < 20) { reading = null; paint(); say.note("No text could be read here. If it is a photo or a scan, try a clearer one."); return false; }
      var names = got.terms && got.terms.length ? got.terms : await termsOf(got.text, job);
      live(job);
      var terms = topicTerms(names.filter(function (t) { return typeof t === "string"; }), got.text);
      reading = null;
      pdf = { name: now.name, text: got.text, parts: split(got.text), terms: terms, refs: printedReferences(got.text), found: got.pages ? versesOf(got.pages) : runs(got.found || []), pages: got.pages || null, count: got.count || 0, file: now, device: Boolean(got.device),
        queries: got.queries || [], template: template ? template.id : "", prompt: prompt, title: template && !now.ready ? template.title : "" };
      paint();
      say.pdfRead(pdf, pdf.pages ? view(pdf) : null);
      return true;
    } catch (error) {
      if (error && error.name === "AbortError") return false;
      if (reading === job) { reading = null; paint(); }
      console.error("PDF reading failed", error);
      say.note("The PDF could not be read. Check the connection and send it again.");
      return false;
    }
  }

  // The read text for the chat bubble, with its doubtful words. A correction changes the text that later questions use.
  function view(now) {
    var box = document.createElement("div");
    box.append(window.anvOcrView(now.pages, function () { now.text = textOf(now.pages); now.parts = split(now.text); now.refs = printedReferences(now.text); now.found = versesOf(now.pages); }));
    if (!now.device) return box;
    var row = document.createElement("p"), keep = document.createElement("button");
    row.className = "drawer-tools"; keep.type = "button";
    keep.textContent = now.count > now.pages.length ? "Read more of the " + now.count + " pages, search and download" : "Keep as a book: search and download";
    keep.addEventListener("click", async function () {
      keep.disabled = true;
      try {
        if (!window.anvShelf) await script("/assets/ocr/shelf.js?v=1");
        var id = String(Date.now()), photos = now.file.photos;
        await window.anvShelf.saveFile({ id: id, blobs: photos || [now.file] });
        await window.anvShelf.saveBook({ id: id, title: now.name.replace(/\.[a-z0-9]+$/i, ""), kind: photos ? "photos" : "pdf", count: now.count, added: new Date().toISOString(), who: "", fixes: {}, swaps: [], todo: [] });
        for (var i = 0; i < now.pages.length; i++) await window.anvShelf.savePage(Object.assign({}, now.pages[i], { book: id }));
        location.href = "/ocr?book=" + id;
      } catch (error) { console.error(error); keep.disabled = false; window.anvChat.note("The book could not be kept: there is no room left on this device."); }
    });
    row.append(keep); box.append(row);
    return box;
  }

  window.anvPdf = {
    attached: function () { return Boolean(file); },
    current: function () { return pdf; },
    // What is in the box, as the chat should show it: a long OCR prompt by its name, a question as it is.
    label: function (value) { var t = file && file.ready ? null : chosen(value); return t ? t.title.replace(/^T\d\s*/, "") : ""; },
    // Reads for what is in the box and returns the question to answer, or "" when nothing could be read.
    prepare: async function (value) {
      var t = chosen(value);
      if (!await read(t, t ? value.trim() : "")) return "";
      return t ? AFTER[t.id].ask : value;
    },
    // The searches for a question: [{ term, q }]. "gaps" looks at each term on its own, so each can become a direction.
    searches: function (question) {
      var ready = Object.keys(AFTER).map(function (id) { return AFTER[id]; }).filter(function (a) { return a.ask === question; })[0], t = pdf.terms;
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
      // The search lines the OCR prompt wrote from the page are used where they name the term.
      return t.slice(0, 4).map(function (x) {
        var line = pdf.queries.filter(function (q) { return plain(q).indexOf(x.plain) !== -1 && q.length < 160; })[0];
        return { term: x, q: line || "Research on " + both(x) };
      });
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

  // A page sent here from /ocr ("Ask ANVESHA about this page"): its text is already read, so no OCR runs again.
  (async function () {
    if (!/[?&]from=ocr\b/.test(location.search)) return;
    history.replaceState(null, "", location.pathname);
    var sent = null;
    try { sent = JSON.parse(localStorage.getItem("anv-ocr-ask")); localStorage.removeItem("anv-ocr-ask"); } catch (error) { console.warn("The page from the OCR reader did not arrive", error); }
    if (!sent || !sent.text || Date.now() - sent.at > 600000) return;
    file = { name: sent.name, ready: { text: sent.text, found: sent.refs || [], device: !sent.checked } };
    window.anvChat.open();
    paint();
    try { await loadTemplates(); } catch (error) { console.warn("The ready prompts did not load", error); }
    offer(0);
  })();

  var menu = $("anv-clipmenu");
  function toggle(open) { menu.hidden = !open; $("anv-clip").setAttribute("aria-expanded", String(open)); }
  $("anv-clip").addEventListener("click", function () { toggle(menu.hidden); });
  document.addEventListener("click", function (event) { if (!event.target.closest("#anv-clipmenu, #anv-clip")) toggle(false); });
  $("anv-pickfile").addEventListener("click", function () { toggle(false); window.anvCamera.choose($("uploadFile")); });
  $("anv-pickphoto").addEventListener("click", async function () {
    toggle(false);
    var photos = await window.anvCamera.take();
    if (photos && photos.length) attach(photos);
    else if (!photos) window.anvCamera.choose($("uploadPhoto"));
  });
  ["uploadFile", "uploadPhoto"].forEach(function (id) {
    $(id).addEventListener("change", function () {
      var files = Array.from(this.files || []);
      this.value = "";
      if (files.length) attach(files);
    });
  });
  if (window.anvCamera.lost) { window.anvChat.open(); window.anvChat.note(window.anvCamera.help); }
  $("anv-skip").addEventListener("click", function () { offer(at + 1); $("drawerChatInput").focus(); });
  $("anv-pdfclose").addEventListener("click", forget);
})();
