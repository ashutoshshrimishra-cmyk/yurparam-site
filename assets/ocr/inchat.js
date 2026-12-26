/* The text of a read PDF or photo inside the chat: doubtful words are marked, a press shows the word cut out of the scan with
   suggestions, and the corrected text is what the next question uses. */
(function () {
  "use strict";
  var C = window.anvOcrCore, O = window.anvOcr;
  function el(tag, props, kids) { var e = document.createElement(tag); Object.assign(e, props || {}); (kids || []).forEach(function (k) { e.append(k); }); return e; }
  function words(page) { var out = []; page.lines.forEach(function (l) { l.words.forEach(function (w) { out.push(w); }); }); return out; }
  var WHY = { number: "This number does not follow the verse numbers around it.", letters: "These letters cannot stand together.", unknown: "This word is not in the word list.", unclear: "The print is unclear here." };

  async function crop(page, w) {
    if (!page.image || !w.box) return null;
    var pad = Math.round((w.box[3] - w.box[1]) * 0.5) + 6, x = Math.max(0, w.box[0] - pad * 3), y = Math.max(0, w.box[1] - pad), W = Math.min(page.w, w.box[2] + pad * 3) - x, H = Math.min(page.h, w.box[3] + pad) - y;
    var img = new Image(), url = URL.createObjectURL(page.image);
    try { img.src = url; await img.decode(); } catch (error) { console.warn(error); URL.revokeObjectURL(url); return null; }
    var c = el("canvas", { width: W, height: H }), g = c.getContext("2d");
    g.drawImage(img, x, y, W, H, 0, 0, W, H); URL.revokeObjectURL(url);
    g.strokeStyle = "#08706a"; g.lineWidth = 2; g.strokeRect(w.box[0] - x - 3, w.box[1] - y - 3, w.box[2] - w.box[0] + 6, w.box[3] - w.box[1] + 6);
    return c;
  }

  // pages: as engine.readPage or engine.checkText gives them; changed() is called after each correction.
  window.anvOcrView = function (pages, changed) {
    var root = el("div", { className: "anv-read" }), head = el("p"), body = el("div", { className: "anv-read-text", lang: "sa" }), fix = el("div", { className: "anv-read-fix", hidden: true });
    root.append(head, fix, body);
    function all() { var out = []; pages.forEach(function (p) { words(p).forEach(function (w) { out.push({ p: p, w: w }); }); }); return out; }
    function paint() {
      var left = all().filter(function (x) { return x.w.doubt; }).length;
      head.textContent = left ? left + (left === 1 ? " doubtful word is" : " doubtful words are") + " marked. Press a word to correct it." : "No doubtful words left.";
      body.replaceChildren.apply(body, pages.map(function (p, n) {
        return el("div", {}, (pages.length > 1 ? [el("small", { textContent: "Page " + (p.n || n + 1), lang: "en" })] : []).concat(p.lines.map(function (l) {
          return el("p", {}, l.words.reduce(function (out, w) {
            var s = el(w.doubt ? "button" : "span", { textContent: w.text });
            if (w.doubt) { s.type = "button"; s.onclick = function () { open(p, w); }; }
            return out.concat(s, " ");
          }, []));
        })));
      }));
    }
    async function open(p, w) {
      var input = el("input", { value: w.text, lang: "sa", autocomplete: "off", spellcheck: false }), choices = el("div", { className: "anv-read-row" }), seen = {}, why = w.doubt;
      input.setAttribute("aria-label", "Correct word");
      function offer(text, note) {
        if (!text || seen[text]) return; seen[text] = true;
        choices.append(el("button", { type: "button", lang: "sa", onclick: function () { input.value = text; save(); } }, note ? [text + " ", el("small", { textContent: note, lang: "en" })] : [text]));
      }
      function save() {
        w.text = input.value.normalize("NFC").replace(/[\u200b-\u200d]/g, "").replace(/\s+/g, " ").trim(); w.fixed = true; delete w.doubt; delete w.other;
        O.texts().catch(function () { return null; }).then(function (lib) {
          var from = all().findIndex(function (x) { return x.w === w; });
          C.check(p, lib); changed(); paint();
          var next = all().slice(from + 1).filter(function (x) { return x.w.doubt; })[0] || all().filter(function (x) { return x.w.doubt; })[0];
          if (next) open(next.p, next.w); else fix.hidden = true;
        });
      }
      input.onkeydown = function (e) { if (e.key === "Enter") { e.preventDefault(); save(); } };
      offer(w.text, "as read"); if (w.other) offer(C.edges(w.text, w.other.text), w.other.ref);
      fix.replaceChildren(el("p", { textContent: why === "verse" && w.other ? w.other.ref + " has a different reading here. Keep what is printed." : WHY[why] || "Check this word." }), choices,
        el("div", { className: "anv-read-row" }, [input, el("button", { type: "button", textContent: "Save and next", onclick: save }), el("button", { type: "button", textContent: "Close", onclick: function () { fix.hidden = true; } })]));
      fix.hidden = false;
      var picture = await crop(p, w); if (picture && input.isConnected) fix.prepend(picture);
      fix.scrollIntoView({ block: "center" });
      var lib = await O.texts().catch(function () { return null; });
      if (lib && input.isConnected) lib.suggest(w.text.replace(/^[^\u0900-\u0963]+|[^\u0900-\u0963]+$/g, ""), [], 4).forEach(function (s) { offer(C.edges(w.text, s)); });
    }
    paint();
    return root;
  };
})();
