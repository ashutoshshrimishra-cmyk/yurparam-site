/* Reads Sanskrit pages on the reader's own device: opens a PDF or a picture, cleans each page, runs our Devanagari model
   (tesseract.js, assets/ocr/anv.traineddata.gz) and checks what was read. Nothing is uploaded. */
(function () {
  "use strict";
  var CDN = "https://cdn.jsdelivr.net/npm/", HERE = new URL(".", document.currentScript.src).href;
  var TESS = CDN + "tesseract.js@5.1.1/dist/", PDFJS = CDN + "pdfjs-dist@3.11.174/legacy/build/";
  var TEXT_HEIGHT = 42;          // size at which the model reads best, measured on scanned books (docs/OCR.md)
  // A phone has little memory for a web page: pages are drawn smaller there.
  var SMALL = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent) || (navigator.deviceMemory || 8) <= 4, WIDE = SMALL ? 1700 : 2200, MOST = SMALL ? 5.5e6 : 9e6;
  var C = window.anvOcrCore, loading = {}, library = null, pool = [], idle = [], waiting = [];

  function script(src) {
    return loading[src] = loading[src] || new Promise(function (done, fail) {
      var el = document.createElement("script");
      el.src = src; el.onload = done;
      el.onerror = function () { el.remove(); delete loading[src]; fail(new Error("not loaded: " + src)); };
      document.head.appendChild(el);
    });
  }
  async function openPdf(blob) {
    if (!window.pdfjsLib) await script(PDFJS + "pdf.min.js");
    window.pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS + "pdf.worker.min.js";
    return window.pdfjsLib.getDocument({ data: await blob.arrayBuffer() }).promise;
  }
  function canvas(w, h) { var c = document.createElement("canvas"); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; }
  async function pdfPage(doc, number) {
    var page = await doc.getPage(number), view = page.getViewport({ scale: 1 });
    view = page.getViewport({ scale: Math.min(4, WIDE / view.width) });
    var c = canvas(view.width, view.height);
    await page.render({ canvasContext: c.getContext("2d"), viewport: view }).promise;
    page.cleanup();
    return c;
  }
  // Drawn straight from an <img>: a full-size bitmap of a phone photo alone can take 200 MB.
  async function picture(blob) {
    var img = new Image(), url = URL.createObjectURL(blob);
    try {
      img.src = url;
      await new Promise(function (done, fail) { img.onload = done; img.onerror = function () { fail(new Error("this picture cannot be opened")); }; });
      var k = Math.min(1, WIDE * 1.18 / Math.max(img.naturalWidth, img.naturalHeight * 0.7)), c = canvas(img.naturalWidth * k, img.naturalHeight * k);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      return c;
    } finally { img.src = ""; URL.revokeObjectURL(url); }
  }
  function gray(c) { return C.toGray(c.getContext("2d", { willReadFrequently: true }).getImageData(0, 0, c.width, c.height).data, c.width, c.height); }
  // Even light, level lines, and letters of the size the model reads best.
  function clean(source) {
    var g = C.evenLight(gray(source), source.width, source.height), w = source.width, h = source.height;
    var flat = canvas(w, h), ctx = flat.getContext("2d"), data = ctx.createImageData(w, h);
    for (var i = 0, p = 0; i < g.length; i++, p += 4) { data.data[p] = data.data[p + 1] = data.data[p + 2] = g[i]; data.data[p + 3] = 255; }
    ctx.putImageData(data, 0, 0); data = null; source.width = 0;
    var turn = C.skewAngle(g, w, h), tall = C.textHeight(g, w, h), k = tall ? Math.min(2.5, Math.max(0.35, TEXT_HEIGHT / tall)) : 1;
    if (w * k < 700) k = 700 / w;
    if (w * k * h * k > MOST) k = Math.sqrt(MOST / (w * h));
    var out = canvas(w * k, h * k), o = out.getContext("2d");
    o.fillStyle = "#fff"; o.fillRect(0, 0, out.width, out.height); o.imageSmoothingQuality = "high";
    if (turn) { o.translate(out.width / 2, out.height / 2); o.rotate(-turn * Math.PI / 180); o.translate(-out.width / 2, -out.height / 2); }
    o.drawImage(flat, 0, 0, out.width, out.height);
    flat.width = 0;
    return { canvas: out, turn: turn, columns: C.columns(gray(out), out.width, out.height) };
  }

  async function newWorker() {
    if (!window.Tesseract) await script(TESS + "tesseract.min.js");
    var worker = await window.Tesseract.createWorker("anv", 1, { workerPath: TESS + "worker.min.js", corePath: CDN + "tesseract.js-core@5.1.1", langPath: HERE.replace(/\/$/, ""), gzip: true, cachePath: "anv-ocr-2" });
    return worker;
  }
  async function borrow() {
    if (idle.length) return idle.pop();
    var most = (navigator.hardwareConcurrency || 2) >= 6 && !/Mobi|Android/i.test(navigator.userAgent) ? 2 : 1;
    if (pool.length < most) {
      var made = newWorker(); pool.push(made);
      try { return await made; } catch (error) { pool.splice(pool.indexOf(made), 1); throw error; }
    }
    return new Promise(function (done) { waiting.push(done); });
  }
  function giveBack(worker) { if (waiting.length) waiting.shift()(worker); else idle.push(worker); }

  // The three open texts and the word list, for checking. Without them the page is still read.
  function texts() {
    return library = library || Promise.all([fetch(HERE + "verses.json?v=1").then(function (r) { if (!r.ok) throw new Error("verses " + r.status); return r.json(); }), fetch(HERE + "words.txt?v=1").then(function (r) { if (!r.ok) throw new Error("words " + r.status); return r.text(); })])
      .then(function (d) { return new C.Library(d[0], d[1]); }).catch(function (error) { library = null; throw error; });
  }

  function build(data) {
    var lines = [];
    (data.lines || []).forEach(function (l) {
      var words = l.words.map(function (w) { return { text: C.tidy(w.text), raw: C.tidy(w.text), conf: Math.round(w.confidence), box: [w.bbox.x0, w.bbox.y0, w.bbox.x1, w.bbox.y1] }; }).filter(function (w) { return w.text.trim() && !(w.conf < 80 && /^[^\p{L}\p{M}\p{N}।॥()]+$/u.test(w.text)); });   // a speck read as a mark
      // Specks at the edge of a scan are read as single marks.
      if (!words.some(function (w) { return /[\p{L}\p{N}।॥]/u.test(w.text); })) return;
      lines.push({ box: [l.bbox.x0, l.bbox.y0, l.bbox.x1, l.bbox.y1], words: words });
    });
    return { lines: lines };
  }
  function pageText(page) { return page.lines.map(function (l) { return l.words.map(function (w) { return w.text; }).join(" "); }).join("\n"); }
  function jpeg(c, quality) { return new Promise(function (done) { c.toBlob(done, "image/jpeg", quality); }); }

  async function readPage(source) {
    var ready = clean(source), worker = await borrow(), result;
    // One column of print is read as one block, which keeps broken and noisy lines whole (docs/SANSKRIT_OCR.md).
    try { await worker.setParameters({ tessedit_pageseg_mode: ready.columns ? "3" : "6" }); result = await worker.recognize(ready.canvas, {}, { text: true, blocks: true }); } finally { giveBack(worker); }
    var lib = await texts().catch(function (error) { console.warn("Checking without the texts", error); return null; });
    var page = C.check(build(result.data), lib);
    page.w = ready.canvas.width; page.h = ready.canvas.height; page.turn = ready.turn;
    page.image = await jpeg(ready.canvas, 0.72);
    page.info = C.structure(pageText(page).split("\n"));
    ready.canvas.width = 0;
    return page;
  }
  // Text that was read elsewhere (typed, or by the server), checked like our own: verses, impossible letters, unknown words.
  async function checkText(text) {
    var lib = await texts().catch(function (error) { console.warn("Checking without the texts", error); return null; });
    var page = C.check({ lines: String(text).split("\n").map(function (l) { return { words: l.split(/\s+/).filter(Boolean).map(function (w) { return { text: w, raw: w, conf: 95 }; }) }; }).filter(function (l) { return l.words.length; }) }, lib);
    page.info = C.structure(pageText(page).split("\n"));
    return page;
  }
  // Gives the memory back; everything loads again when it is next needed. Not while a page is being read.
  function release() { if (idle.length === pool.length) { stop(); library = null; } }
  async function stop() { var all = pool; pool = []; idle = []; waiting = []; for (var i = 0; i < all.length; i++) try { (await all[i]).terminate(); } catch (error) { /* it never started */ } }

  window.anvOcr = { openPdf: openPdf, pdfPage: pdfPage, picture: picture, readPage: readPage, texts: texts, checkText: checkText, release: release, pageText: pageText, stop: stop };
})();
