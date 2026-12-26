/* The Sanskrit OCR page: books on this device, reading page after page, correcting doubtful words beside the scan,
   search, downloads, and handing a page to the ANVESHA chat. */
(function () {
  "use strict";
  var C = window.anvOcrCore, O = window.anvOcr, S = window.anvShelf;
  var book = null, page = null, at = -1, busy = null, lib = null, imageUrl = "", scores = {};
  function $(id) { return document.getElementById(id); }
  function el(tag, props, kids) { var e = document.createElement(tag); Object.assign(e, props || {}); (kids || []).forEach(function (k) { e.append(k); }); return e; }
  function say(text, still) { $("status").hidden = !text; $("status").textContent = text || ""; $("status").classList.toggle("still", Boolean(still)); }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many || one + "s"); }
  function words(p) { var out = []; (p.lines || []).forEach(function (l) { l.words.forEach(function (w) { out.push(w); }); }); return out; }
  function doubtful(p) { return words(p).filter(function (w) { return w.doubt; }).length; }

  /* ---------- adding and reading ---------- */
  async function add(files) {
    files = Array.from(files || []);
    var pdf = files.filter(function (f) { return f.type === "application/pdf" || /\.pdf$/i.test(f.name); })[0], photos = files.filter(function (f) { return /^image\//.test(f.type); });
    if (!pdf && !photos.length) { say("That file cannot be read. Choose a PDF, a JPG or a PNG.", true); return; }
    say("Opening " + (pdf || photos[0]).name);
    var count = photos.length, name = (pdf || photos[0]).name.replace(/\.[a-z0-9]+$/i, "");
    if (pdf) {
      try { count = (await O.openPdf(pdf)).numPages; }
      catch (error) { console.error(error); say(/password/i.test(error && error.name) ? "This PDF is locked with a password. Save a copy without the password and add that." : "This PDF could not be opened. The file may be damaged.", true); return; }
    }
    var next = { id: String(Date.now()), title: name, kind: pdf ? "pdf" : "photos", count: count, added: new Date().toISOString(), who: "", fixes: {}, swaps: [], todo: [] };
    try { await S.saveFile({ id: next.id, blobs: pdf ? [pdf] : photos }); await S.saveBook(next); }
    catch (error) { console.error(error); say("There is no room left on this device for this book. Delete a book you no longer need, then add it again.", true); return; }
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist();
    say("");
    await openBook(next.id);
    if (count > 1 && pdf) askRange(1, Math.min(count, 10)); else await queue(1, count);
  }
  function askRange(from, to) {
    var d = $("range");
    $("rangeNote").textContent = "This book has " + plural(book.count, "page") + ". You can read more pages at any time.";
    $("r1").max = $("r2").max = book.count; $("r1").value = from; $("r2").value = to;
    d.returnValue = "no"; d.showModal();
    d.onclose = function () { if (d.returnValue === "go") queue(Number($("r1").value) || 1, Number($("r2").value) || 1); };
  }
  async function queue(from, to) {
    var a = Math.max(1, Math.min(from, to)), b = Math.min(book.count, Math.max(from, to)), have = new Set((await S.pages(book.id)).map(function (p) { return p.n; }));
    for (var n = a; n <= b; n++) if (!have.has(n) && book.todo.indexOf(n) === -1) book.todo.push(n);
    book.todo.sort(function (x, y) { return x - y; });
    await S.saveBook(book); await strip(); if (!page) await show(book.todo[0] || a);
    work();
  }
  async function work() {
    if (busy) return;
    var job = busy = { id: book.id }, now = await S.book(job.id), doc = null, blobs = null, started = 0, did = 0;
    try {
      while (now && now.todo.length && busy === job) {
        var n = now.todo[0], left = now.todo.length;
        say("Reading page " + n + (left > 1 ? ", " + plural(left - 1, "page") + " to go" : "") + (started ? ". About " + Math.max(1, Math.round((Date.now() - started) / did * left / 60000)) + " min left" : ". The first page takes longer"));
        if (!blobs) { blobs = (await S.file(job.id)).blobs; if (now.kind === "pdf") doc = await O.openPdf(blobs[0]); }
        var t = Date.now(), read = null, failed = "";
        try { read = await O.readPage(now.kind === "pdf" ? await O.pdfPage(doc, n) : await O.picture(blobs[n - 1])); }
        catch (error) { console.error("Page " + n, error); failed = String(error && error.message || error); if (/not loaded|network|fetch|NetworkError/i.test(failed)) throw error; read = { lines: [], found: [], info: {}, w: 1, h: 1, image: null, failed: true }; }
        if (busy !== job) return;
        now = await S.book(job.id); if (!now) break;
        read.book = job.id; read.n = n; useFixes(read, now); await S.savePage(read);
        now.todo = now.todo.filter(function (x) { return x !== n; }); await S.saveBook(now);
        if (did) { /* the first page includes loading the model */ } else started = Date.now() - (Date.now() - t);
        did++;
        if (book && book.id === job.id) { book.todo = now.todo; await strip(); if (current === n || !page) await show(n); }
      }
      say(""); O.stop();
    } catch (error) {
      console.error(error); say("Reading stopped: the model could not be loaded. Check the connection, then press Read more pages.", true);
    } finally { if (busy === job) busy = null; }
    if (book && book.id !== job.id && book.todo.length) work();
  }
  // Corrections the reader asked to use everywhere in this book.
  function useFixes(p, b) { words(p).forEach(function (w) { if (!w.fixed && b.fixes[w.raw] !== undefined) { w.text = b.fixes[w.raw]; w.fixed = true; delete w.doubt; delete w.other; } }); }

  /* ---------- the shelf ---------- */
  async function shelf() {
    book = null; page = null; closeFix(); $("book").hidden = true; $("shelf").hidden = false;
    var list = (await S.books()).sort(function (a, b) { return b.id - a.id; }), ul = $("books"); ul.replaceChildren();
    for (var i = 0; i < list.length; i++) {
      var pages = await S.pages(list[i].id), done = pages.filter(function (p) { return p.checkedBy; }).length;
      ul.append(el("li", {}, [el("button", { type: "button", onclick: openBook.bind(null, list[i].id) }, [el("b", { textContent: list[i].title }), el("span", { textContent: pages.length + " of " + plural(list[i].count, "page") + " read, " + done + " checked" })])]));
    }
    $("nobooks").hidden = list.length > 0;
  }
  var current = 0;
  async function openBook(id, n) {
    book = await S.book(id); if (!book) return shelf();
    page = null; current = 0; $("shelf").hidden = true; $("book").hidden = false; $("title").textContent = book.title; $("who").value = book.who || localStorage.getItem("anv-ocr-who") || "";
    var pages = await strip();
    var first = n || (pages.filter(function (p) { return !p.checkedBy; })[0] || pages[0] || { n: book.todo[0] || 1 }).n;
    await show(first);
    O.texts().then(function (l) { lib = l; }).catch(function () { lib = null; });
    if (book.todo.length) work();
  }
  async function strip() {
    var pages = await S.pages(book.id), by = {}, nav = $("pages"), all = pages.map(function (p) { by[p.n] = p; return p.n; }).concat(book.todo).sort(function (a, b) { return a - b; });
    nav.replaceChildren.apply(nav, all.map(function (n) {
      var p = by[n], b = el("button", { type: "button", textContent: n, onclick: function () { show(n); } });
      if (p && p.checkedBy) { b.className = "is-checked"; b.title = "Checked by " + p.checkedBy; } else if (!p) { b.className = "is-waiting"; b.title = "Not read yet"; }
      if (n === current) b.setAttribute("aria-current", "page");
      return b;
    }));
    $("more").hidden = all.length >= book.count;
    score(pages);
    return pages;
  }
  // How right the reading was, counted from the corrections on checked pages.
  function score(pages) {
    var letters = 0, wrong = 0, done = 0;
    pages.forEach(function (p) {
      if (!p.checkedBy) return; done++;
      words(p).forEach(function (w) { var a = C.keyOf(w.raw), b = C.keyOf(w.text); letters += Math.max(a.length, b.length); if (a !== b) wrong += C.distance(a, b, 99); });
    });
    $("score").textContent = pages.length + " of " + plural(book.count, "page") + " read, " + done + " checked" + (letters > 200 ? ". On the checked pages the OCR had " + wrong.toLocaleString() + " of " + letters.toLocaleString() + " letters wrong." : ".");
  }

  /* ---------- one page ---------- */
  async function show(n) {
    closeFix(); current = n; page = await S.page(book.id, n) || null;
    if (imageUrl) URL.revokeObjectURL(imageUrl); imageUrl = "";
    Array.from($("pages").children).forEach(function (b) { if (b.textContent === String(n)) { b.setAttribute("aria-current", "page"); b.scrollIntoView({ block: "nearest", inline: "nearest" }); } else b.removeAttribute("aria-current"); });
    var there = page && page.image; $("sheet").hidden = !there; $("waiting").hidden = Boolean(there);
    $("waiting").textContent = page && page.failed ? "This page could not be read." : "Page " + n + " has not been read yet.";
    document.querySelector(".side").hidden = !page; $("ask").disabled = !page || !page.lines.length; $("saveAs").disabled = !page;
    if (!page) return;
    if (there) { imageUrl = URL.createObjectURL(page.image); $("scan").src = imageUrl; $("scan").alt = "Scan of page " + n; }
    $("f-page").value = page.info.page || ""; $("f-section").value = page.info.section || ""; $("f-chapter").value = page.info.chapter || "";
    pageHint();
    paint();
  }
  // Printed page numbers run with the scans: when most other pages agree on the distance and this one does not, say so.
  async function pageHint() {
    var here = page, count = {}, best = null, hint = $("pageHint"); hint.hidden = true;
    (await S.pages(book.id)).forEach(function (p) { var n = Number(p.info && p.info.page); if (n && p.n !== here.n) count[n - p.n] = (count[n - p.n] || 0) + 1; });
    Object.keys(count).forEach(function (d) { if (best === null || count[d] > count[best]) best = d; });
    if (here !== page || best === null || count[best] < 2) return;
    var want = here.n + Number(best); if (want < 1 || String(want) === String(here.info.page)) return;
    hint.textContent = "By the other pages: " + want + ". Use it"; hint.hidden = Boolean(here.checkedBy);
    hint.onclick = async function () { here.info.page = $("f-page").value = String(want); hint.hidden = true; await S.savePage(here); };
  }
  var spans = [], boxes = [];
  function paint() {
    var list = words(page), box = $("boxes"), ol = $("lines"), i = 0, heads = {}, inside = {};
    page.found.forEach(function (f) { heads[f.first] = f; for (var k = f.first; k <= f.last; k++) inside[k] = true; });
    spans = []; boxes = []; box.replaceChildren(); ol.replaceChildren();
    page.lines.forEach(function (l) {
      var li = el("li"), notes = [];
      l.words.forEach(function (w) {
        var k = i++, f = heads[k], b = el("i"), s = el("span", { textContent: w.text || "∅" });
        if (f) notes.push(f.ref + " (" + f.work + "), " + f.same + " of 100 letters the same");
        if (inside[k]) li.className = "verse";
        [b, s].forEach(function (x) { x.classList.toggle("doubt", Boolean(w.doubt)); x.onclick = function () { openFix(k); }; });
        s.classList.toggle("fixed", Boolean(w.fixed && w.raw !== w.text));
        if (w.doubt) { s.tabIndex = 0; s.setAttribute("role", "button"); s.onkeydown = function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openFix(k); } }; }
        b.style.cssText = "left:" + 100 * w.box[0] / page.w + "%;top:" + 100 * w.box[1] / page.h + "%;width:" + 100 * (w.box[2] - w.box[0]) / page.w + "%;height:" + 100 * (w.box[3] - w.box[1]) / page.h + "%";
        box.append(b); li.append(s, " "); spans[k] = s; boxes[k] = b;
      });
      notes.reverse().forEach(function (t) { li.prepend(el("small", { textContent: t })); });
      ol.append(li);
    });
    var d = doubtful(page);
    $("doubts").textContent = !list.length ? "No text was found on this page." : page.checkedBy ? "Checked by " + page.checkedBy + " on " + new Date(page.checkedAt).toLocaleDateString() + "." : d ? plural(d, "doubtful word") + ". Press a marked word to compare it with the scan." : "No doubtful words left. Read the page once against the scan, then mark it as checked.";
    $("checked").textContent = page.checkedBy ? "Open this page for changes" : d ? "Check the " + plural(d, "doubtful word") : "Mark this page as checked";
    $("who").hidden = Boolean(page.checkedBy);
    $("versesFound").replaceChildren.apply($("versesFound"), page.found.length ? [el("details", {}, [el("summary", { textContent: "Verses found in the open texts (" + page.found.length + ")" })].concat(page.found.map(function (f) { return el("p", { lang: "sa" }, [f.text + " ", el("small", { textContent: f.ref + ", " + f.work, lang: "en" })]); })))] : []);
  }

  /* ---------- correcting ---------- */
  var WHY = { number: "This number does not follow the verse numbers around it.", letters: "These letters cannot stand together in Devanagari.", unknown: "This word is not in the word list.", unclear: "The print is unclear here." };
  function openFix(k) {
    if (page.checkedBy) return;
    var w = words(page)[k]; if (!w) return;
    if (at >= 0 && spans[at]) { spans[at].classList.remove("on"); boxes[at].classList.remove("on"); }
    at = k; spans[k].classList.add("on"); boxes[k].classList.add("on"); document.body.classList.add("fixing"); $("fix").hidden = false;
    $("why").textContent = w.doubt === "verse" ? w.other.ref + " has a different reading here. Keep what is printed on the scan." : WHY[w.doubt] || (w.fixed ? "You have already looked at this word." : "Change the word if the scan shows something else.");
    crop(w); $("word").value = w.text;
    var choices = [], seen = {};
    function offer(text, note) { if (!text || seen[text]) return; seen[text] = true; choices.push(el("button", { type: "button", lang: "sa", onclick: function () { $("word").value = text; save(); } }, note ? [text + " ", el("small", { textContent: note, lang: "en" })] : [text])); }
    offer(w.text, "as read"); if (w.other) offer(edges(w.text, w.other.text), w.other.ref); if (w.raw !== w.text) offer(w.raw, "first reading");
    if (lib && w.doubt) lib.suggest(bare(w.text), book.swaps, 5).forEach(function (s) { offer(edges(w.text, s)); });
    $("choices").replaceChildren.apply($("choices"), choices);
    sameWords(w).then(function (n) { if (at !== k) return; $("sameRow").hidden = !n; $("same").checked = false; $("sameText").textContent = "Do the same for " + plural(n, "more place") + " in this book where the OCR read “" + w.raw + "”"; });
    boxes[k].scrollIntoView({ block: "nearest" }); spans[k].scrollIntoView({ block: "nearest" });
  }
  function bare(t) { return t.replace(/^[^\u0900-\u0963]+|[^\u0900-\u0963]+$/g, ""); }
  var edges = C.edges;
  function crop(w) {
    var c = $("crop"), img = $("scan"), pad = Math.round((w.box[3] - w.box[1]) * 0.5) + 6, side = pad * 3, x = Math.max(0, w.box[0] - side), y = Math.max(0, w.box[1] - pad), W = Math.min(page.w, w.box[2] + side) - x, H = Math.min(page.h, w.box[3] + pad) - y, k = Math.min(4, 90 / H, 640 / W);
    k = Math.max(k, 1); c.width = W * k; c.height = H * k;
    var g = c.getContext("2d"); g.drawImage(img, x, y, W, H, 0, 0, c.width, c.height); g.strokeStyle = "#08706a"; g.lineWidth = 2;
    g.strokeRect((w.box[0] - x) * k - 3, (w.box[1] - y) * k - 3, (w.box[2] - w.box[0]) * k + 6, (w.box[3] - w.box[1]) * k + 6);
  }
  async function sameWords(w) { var n = 0; (await S.pages(book.id)).forEach(function (p) { if (p.checkedBy) return; words(p === page ? page : p).forEach(function (x) { if (!x.fixed && x.raw === w.raw) n++; }); }); return Math.max(0, n - (w.fixed ? 0 : 1)); }
  function closeFix() { if (at >= 0 && spans[at]) { spans[at].classList.remove("on"); boxes[at].classList.remove("on"); } at = -1; $("fix").hidden = true; document.body.classList.remove("fixing"); }
  // What the OCR mixes up in this book, learned from the corrections: tried first in the suggestions.
  function learn(from, to) {
    var a = C.keyOf(from), b = C.keyOf(to), s = 0, e = 0;
    while (s < a.length && s < b.length && a[s] === b[s]) s++;
    while (e < a.length - s && e < b.length - s && a[a.length - 1 - e] === b[b.length - 1 - e]) e++;
    var x = a.slice(s, a.length - e), y = b.slice(s, b.length - e);
    if (x && x.length < 4 && y.length < 4 && !book.swaps.some(function (p) { return p[0] === x && p[1] === y; })) { book.swaps.unshift([x, y]); book.swaps = book.swaps.slice(0, 60); }
  }
  async function save() {
    var w = words(page)[at], text = $("word").value.normalize("NFC").replace(/[\u200b-\u200d]/g, "").replace(/\s+/g, " ").trim(), k = at;
    if (!w) return;
    if (text !== w.text && text) learn(w.raw, text);
    w.text = text; w.fixed = true; delete w.doubt; delete w.other;
    if ($("same").checked && !$("sameRow").hidden) {
      book.fixes[w.raw] = text; useFixes(page, book);
      var others = await S.pages(book.id);
      for (var i = 0; i < others.length; i++) if (others[i].n !== page.n && !others[i].checkedBy) { useFixes(others[i], book); await S.savePage(others[i]); }
    }
    C.check(page, lib); page.info.verses = C.structure(O.pageText(page).split("\n")).verses;
    try { await S.savePage(page); await S.saveBook(book); } catch (error) { console.error(error); say("The correction was not saved: there is no room left on this device.", true); return; }
    paint(); at = -1; next(k);
  }
  function next(from) {
    var list = words(page), i;
    for (i = from + 1; i < list.length; i++) if (list[i].doubt) return openFix(i);
    for (i = 0; i <= from && i < list.length; i++) if (list[i].doubt) return openFix(i);
    closeFix(); $("checked").scrollIntoView({ block: "nearest" });
  }
  async function markChecked() {
    if (page.checkedBy) { delete page.checkedBy; delete page.checkedAt; }
    else {
      if (doubtful(page)) return next(-1);
      var who = $("who").value.trim();
      if (!who) { $("who").focus(); say("Write your name first, so that others know who checked the page.", true); return; }
      say(""); book.who = who; localStorage.setItem("anv-ocr-who", who); page.checkedBy = who; page.checkedAt = new Date().toISOString(); await S.saveBook(book);
    }
    await S.savePage(page); paint();
    var pages = await strip(), more = page.checkedBy && pages.filter(function (p) { return !p.checkedBy && p.n > page.n; })[0];
    if (more) show(more.n);
  }

  /* ---------- search ---------- */
  async function search(q) {
    q = q.trim(); if (!q) { $("results").hidden = true; return; }
    if (!$("book").hidden) await shelf();
    var want = C.isNagari(q) ? C.keyOf(q) : C.fold(q), out = [], list = await S.books();
    for (var i = 0; i < list.length && want.length > 1; i++) (await S.pages(list[i].id)).forEach(function (p) {
      var lines = O.pageText(p).split("\n");
      lines.forEach(function (line, n) {
        // A word can go on in the next line.
        var both = line.replace(/-$/, "") + (/-$/.test(line) && lines[n + 1] ? lines[n + 1].split(" ")[0] : ""), low = C.isNagari(q) ? C.keyOf(both) : C.fold(both);
        if (low.indexOf(want) !== -1) out.push({ book: list[i], p: p, line: line });
      });
    });
    $("results").hidden = false; $("resultsTitle").textContent = out.length ? plural(out.length, "line") + " with “" + q + "”" : "No line has “" + q + "”";
    $("hits").replaceChildren.apply($("hits"), out.slice(0, 200).map(function (h) { return el("li", {}, [el("button", { type: "button", onclick: function () { openBook(h.book.id, h.p.n); } }, [el("div", { lang: "sa", textContent: h.line }), el("small", { textContent: h.book.title + ", " + where(h.p) + (h.p.checkedBy ? ", checked" : ", not checked yet") })])]); }));
  }
  function where(p) { return "scan " + p.n + (p.info.page ? ", printed page " + p.info.page : "") + (p.info.section ? ", " + p.info.section : "") + (p.info.chapter ? ", " + p.info.chapter : ""); }

  /* ---------- downloads and chat ---------- */
  function download(blob, name) { var a = el("a", { href: URL.createObjectURL(blob), download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 60000); }
  function asText(pages) {
    return book.title + "\n\n" + pages.map(function (p) {
      var heads = {}, i = 0; p.found.forEach(function (f) { heads[f.last] = (heads[f.last] || []).concat(f.ref + ", " + f.work); });
      return "[" + where(p) + (p.checkedBy ? "; checked by " + p.checkedBy + ", " + p.checkedAt.slice(0, 10) : "; not checked, " + plural(doubtful(p), "doubtful word")) + "]\n" + p.lines.map(function (l) {
        var refs = []; var t = l.words.map(function (w) { refs = refs.concat(heads[i++] || []); return w.text; }).filter(Boolean).join(" ");
        return t + (refs.length ? "   {" + refs.join("; ") + "}" : "");
      }).join("\n");
    }).join("\n\n") + "\n";
  }
  function base64(blob) { return new Promise(function (done, fail) { var r = new FileReader(); r.onload = function () { done(r.result); }; r.onerror = function () { fail(r.error); }; r.readAsDataURL(blob); }); }
  async function saveAs(kind) {
    $("saveList").hidden = true; $("saveAs").setAttribute("aria-expanded", "false");
    var pages = (await S.pages(book.id)).filter(function (p) { return p.image; }), name = book.title.replace(/[\\/:*?"<>|]+/g, " ").trim() || "book", i, out = [];
    say("Preparing the file");
    try {
      if (kind === "txt") download(new Blob(["\ufeff" + asText(pages)], { type: "text/plain;charset=utf-8" }), name + ".txt");
      else if (kind === "pdf") {
        for (i = 0; i < pages.length; i++) out.push({ jpeg: new Uint8Array(await pages[i].image.arrayBuffer()), w: pages[i].w, h: pages[i].h, words: words(pages[i]).filter(function (w) { return w.text; }).map(function (w) { return { text: w.text, x0: w.box[0], y0: w.box[1], x1: w.box[2], y1: w.box[3] }; }) });
        download(await C.searchablePdf(out, book.title), name + " searchable.pdf");
      } else {
        for (i = 0; i < pages.length; i++) out.push(Object.assign({}, pages[i], { image: await base64(pages[i].image) }));
        download(new Blob([JSON.stringify({ anveshaOcr: 1, book: book, pages: out })], { type: "application/json" }), name + ".json");
      }
      say("");
    } catch (error) { console.error(error); say("The file could not be made. Try again with fewer pages.", true); }
  }
  async function restore(file) {
    try {
      var data = JSON.parse(await file.text()); if (data.anveshaOcr !== 1) throw new Error("another kind of file");
      var b = Object.assign({}, data.book, { id: String(Date.now()), todo: [] }), n = data.pages.length; b.count = n ? Math.max.apply(null, data.pages.map(function (p) { return p.n; })) : 0;
      for (var i = 0; i < n; i++) await S.savePage(Object.assign({}, data.pages[i], { book: b.id, image: await (await fetch(data.pages[i].image)).blob() }));
      b.copy = true; await S.saveBook(b); say(""); await openBook(b.id);
    } catch (error) { console.error(error); say("This is not a saved copy of a book from this page.", true); }
  }
  function ask() {
    try { localStorage.setItem("anv-ocr-ask", JSON.stringify({ at: Date.now(), name: book.title + ", " + where(page), text: O.pageText(page), refs: page.found.map(function (f) { return f.ref + ", " + f.work; }), checked: page.checkedBy || "" })); }
    catch (error) { console.error(error); say("The page could not be handed to the chat.", true); return; }
    location.href = "/?from=ocr";
  }

  /* ---------- wiring ---------- */
  $("home").onclick = shelf; $("pick").onclick = function () { window.anvCamera.choose($("file")); };
  $("shoot").onclick = async function () { var photos = await window.anvCamera.take(); if (photos && photos.length) add(photos); else if (!photos) window.anvCamera.choose($("camera")); };
  // Caraka Sū. 1.41-48, drawn by us in the look of old printing.
  $("try").onclick = async function () { try { var got = await fetch("assets/ocr/sample.jpg"); if (!got.ok) throw new Error(got.status); add([new File([await got.blob()], "Practice page.jpg", { type: "image/jpeg" })]); } catch (error) { console.error(error); say("The practice page did not load. Check the connection and try again.", true); } };
  ["file", "camera"].forEach(function (id) { $(id).onchange = function () { var f = Array.from(this.files); this.value = ""; if (f.length) add(f); }; });
  ["dragover", "drop", "dragleave"].forEach(function (type) { $("drop").addEventListener(type, function (e) { e.preventDefault(); $("drop").classList.toggle("over", type === "dragover"); if (type === "drop") add(e.dataTransfer.files); }); });
  $("find").onsubmit = function (e) { e.preventDefault(); search($("q").value); }; $("q").oninput = function () { if (!this.value) $("results").hidden = true; };
  $("more").onclick = async function () { if (book.copy) return say("The scan is not on this device. Add the PDF itself to read more pages.", true); if (book.todo.length) return work(); var have = (await S.pages(book.id)).map(function (p) { return p.n; }), last = have.length ? Math.max.apply(null, have) : 0; askRange(Math.min(book.count, last + 1), Math.min(book.count, last + 10)); };
  $("remove").onclick = function () { var d = $("sure"); $("sureText").textContent = "Delete “" + book.title + "” with its scans and corrections from this device? This cannot be undone."; d.returnValue = "no"; d.showModal(); d.onclose = async function () { if (d.returnValue !== "yes") return; if (busy && busy.id === book.id) { busy = null; say(""); } await S.remove(book.id); shelf(); }; };
  $("saveAs").onclick = function () { var open = $("saveList").hidden; $("saveList").hidden = !open; this.setAttribute("aria-expanded", String(open)); };
  document.addEventListener("click", function (e) { if (!e.target.closest(".menu")) $("saveList").hidden = true; });
  Array.from(document.querySelectorAll("[data-save]")).forEach(function (b) { b.onclick = function () { saveAs(b.dataset.save); }; });
  $("restore").onclick = function () { $("copy").click(); }; $("copy").onchange = function () { var f = this.files[0]; this.value = ""; if (f) restore(f); };
  $("ask").onclick = ask; $("checked").onclick = markChecked; $("keep").onclick = save; $("shut").onclick = closeFix;
  $("word").onkeydown = function (e) { if (e.key === "Enter") { e.preventDefault(); save(); } }; document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !$("fix").hidden) closeFix(); });
  [["f-page", "page"], ["f-section", "section"], ["f-chapter", "chapter"]].forEach(function (f) { $(f[0]).onchange = async function () { page.info[f[1]] = this.value.trim(); await S.savePage(page); }; });
  window.anvReader = { add: add };
  (async function () {
    var wanted = /[?&]book=(\d+)/.exec(location.search);
    if (wanted) { history.replaceState(null, "", location.pathname); await openBook(wanted[1]); } else await shelf();
    if (window.anvCamera.lost) say(window.anvCamera.help, true);
  })().catch(function (error) { console.error(error); say("This browser does not allow books to be kept on this device. Turn off private browsing and open the page again.", true); });
})();
