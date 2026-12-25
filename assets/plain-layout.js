/* plain-layout.js
 * Runs last in the fillCards chain. Keeps the page simple for a reader:
 *   - the answer appears under the question, below the picture, in plain words (no raw verse, no citation numbers,
 *     no notes about the model or the search);
 *   - results are shown only in the two cards below the pictures: Ayurveda Perspective and Contemporary Research;
 *     the three-column board above them is hidden;
 *   - "Classical sources used" shows each work, its count and licence; the long credits fold into a "Credits" line.
 * All text is set with textContent.
 */
(function () {
  "use strict";
  var D = document, W = window;
  var NOT_FOUND = "Not found.";

  function arr(x) { return Array.isArray(x) ? x : []; }
  function str(x) { return x === null || x === undefined ? "" : String(x); }
  function noCites(t) { return str(t).replace(/\s*\[\d+(?:\s*[,–-]\s*\d+)*\]/g, "").replace(/\s+/g, " ").trim(); }

  // The plain answer for the reader, from the response. Never a raw verse.
  function plainAnswer(d) {
    var claims = arr(d.grounded_claims).map(function (c) { return noCites(c && c.text); }).filter(Boolean);
    if (d.mode === "grounded_answer" && claims.length) return claims.join(" ");
    var a = str(d.answer).trim();
    if ((d.model_status === "not_working" || d.model_status === "unchecked") && a.indexOf("\n\n") >= 0) a = a.slice(a.indexOf("\n\n") + 2);
    if (/^Retrieved \d+ modern/i.test(a) || /retrieval result, not a generated summary/i.test(a)) {
      var f = arr(d.findings).filter(function (x) { return x && str(x.text).trim(); });
      var refs = arr(d.classical_refs).length;
      var bits = [];
      if (refs) bits.push(refs + " classical passage(s) on this topic are listed below.");
      if (f.length) bits.push("Modern research, in short: " + noCites(f[0].text));
      a = bits.join(" ");
    }
    a = a.split("\n").map(noCites).filter(Boolean).join(" ");
    if (d.mode === "model" && a) a += " (General background, not checked against sources.)";
    return a || NOT_FOUND;
  }

  function researchLine(d) {
    var f = arr(d.findings).filter(function (x) { return x && str(x.text).trim(); });
    var n = arr(d.sources).length;
    if (f.length) return noCites(f[0].text);
    if (n) return n + " study(ies) found; see the list below.";
    return NOT_FOUND;
  }

  function setText(id, value) { var el = D.getElementById(id); if (el) el.textContent = value; }

  function sourcesUsed(d) {
    var list = D.querySelector("#ayurveda-view .dot-list");
    if (!list) return;
    var refs = arr(d.classical_refs);
    while (list.firstChild) list.removeChild(list.firstChild);
    if (!refs.length) { var none = D.createElement("li"); none.textContent = NOT_FOUND; list.appendChild(none); return; }
    var seen = {}, order = [];
    refs.forEach(function (r) {
      var key = str(r.work) || "Classical text";
      if (!seen[key]) { seen[key] = { n: 0, licence: str(r.licence), credit: str(r.attribution) }; order.push(key); }
      seen[key].n += 1;
    });
    order.forEach(function (work) {
      var v = seen[work];
      var li = D.createElement("li");
      var strong = D.createElement("strong");
      strong.textContent = work + " (" + v.n + ")";
      li.appendChild(strong);
      if (v.licence) {
        var lic = D.createElement("span");
        lic.className = "plain-licence";
        lic.textContent = " \u00b7 " + v.licence;
        li.appendChild(lic);
      }
      if (v.credit) {
        var det = D.createElement("details");
        det.className = "plain-credits";
        var sum = D.createElement("summary");
        sum.textContent = "Credits";
        var p = D.createElement("p");
        p.textContent = v.credit.replace(/\s*\([^()]*@[^()]*\)/g, "");   // no e-mail addresses on the page
        det.appendChild(sum);
        det.appendChild(p);
        li.appendChild(det);
      }
      list.appendChild(li);
    });
  }

  function apply(question, d) {
    var board = D.getElementById("lanes-board");
    if (board) board.hidden = true;
    setText("ayuTitle", str(question).trim() || "Your question");
    setText("ayuSummary", plainAnswer(d));
    var rHead = D.querySelector("#research-view .summary-copy h2");
    var rText = D.querySelector("#research-view .summary-copy p");
    if (rHead) rHead.textContent = "Contemporary research";
    if (rText) rText.textContent = researchLine(d);
    var a = plainAnswer(d);
    setText("takeawayText", a === NOT_FOUND ? NOT_FOUND : (a.split(/(?<=[.?!।])\s+/)[0] || a));
    sourcesUsed(d);
  }

  var base = typeof W.fillCards === "function" ? W.fillCards : function () {};
  W.fillCards = function (question, answer, payload) {
    try { base.apply(this, arguments); } catch (e) { if (W.console && console.error) console.error("plain-layout: base fillCards failed", e); }
    if (!payload || typeof payload !== "object") return;
    try { apply(question, payload); } catch (e) { if (W.console && console.error) console.error("plain-layout failed", e); }
  };
  W.__plainAnswer = plainAnswer;
})();
