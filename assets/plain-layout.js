/* plain-layout.js
 * The one renderer of the main ("Integrated") view. It runs last in the fillCards chain and writes every part of the
 * view itself, so the reader sees one plain, consistent page:
 *
 *   Ayurveda Perspective (under the picture)
 *     - the answer in plain words (checked sentences without citation numbers, or a short line from the sources);
 *       never a raw verse, never a note about the model or the search; nothing found -> "Not found."
 *     - Classical References: up to 5 verses, each with its work and verse reference
 *     - Classical sources used: work, count and licence on one line; long credits folded under "Credits"
 *   Contemporary Research Evidence (under the picture)
 *     - one plain line, Key Research Findings (up to 5, deduplicated), Retrieved Studies (title, journal, year, link)
 *   Integrated Takeaway: the first sentence of the answer
 *   Research Gap & Future Directions: 2 or 3 plain, deduplicated lines; the card is hidden when there is nothing useful
 *
 * The three-column board above the cards is hidden. All text is set with textContent; links are https only.
 */
(function () {
  "use strict";
  var D = document, W = window;
  var NOT_FOUND = "Not found.";
  var MAX_REFS = 5, MAX_FINDINGS = 5, MAX_STUDIES = 8, MAX_GAPS = 3;

  /* ---------- small helpers ---------- */
  function arr(x) { return Array.isArray(x) ? x : []; }
  function str(x) { return x === null || x === undefined ? "" : String(x); }
  function q1(sel) { return D.querySelector(sel); }
  function byId(id) { return D.getElementById(id); }
  function el(tag, cls, text) {
    var n = D.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }
  function icon(name) {
    var NS = "http://www.w3.org/2000/svg";
    var svg = D.createElementNS(NS, "svg");
    svg.setAttribute("aria-hidden", "true");
    var use = D.createElementNS(NS, "use");
    use.setAttribute("href", "#icon-" + name);
    svg.appendChild(use);
    return svg;
  }
  function clear(n) { while (n && n.firstChild) n.removeChild(n.firstChild); }
  function setText(id, value) { var n = byId(id); if (n) n.textContent = value; }
  function noCites(t) { return str(t).replace(/\s*\[\d+(?:\s*[,–-]\s*\d+)*\]/g, "").replace(/\s+/g, " ").trim(); }
  function noEmail(t) { return str(t).replace(/\s*\([^()]*@[^()]*\)/g, "").replace(/\S+@\S+/g, "").replace(/\s+/g, " ").trim(); }
  function safeUrl(u) { var t = str(u).trim(); return /^https:\/\//i.test(t) ? t : ""; }
  function firstSentence(t) { var m = str(t).match(/^.*?[.?!।](\s|$)/); return m ? m[0].trim() : str(t).trim(); }
  function words(t) { return str(t).toLowerCase().replace(/[^a-z\u0900-\u097f ]+/g, " ").split(/\s+/).filter(function (w) { return w.length > 3; }); }
  // Two lines say the same thing when most of their longer words are shared.
  function sameIdea(a, b) {
    var wa = words(a), wb = words(b);
    if (!wa.length || !wb.length) return a === b;
    var set = {}, shared = 0;
    wa.forEach(function (w) { set[w] = true; });
    wb.forEach(function (w) { if (set[w]) shared += 1; });
    return shared / Math.min(wa.length, wb.length) >= 0.6;
  }
  function dedupe(list) {
    var out = [];
    list.forEach(function (t) { if (t && !out.some(function (o) { return sameIdea(o, t); })) out.push(t); });
    return out;
  }
  function listOf(container, items, makeItem) {
    if (!container) return;
    clear(container);
    if (!items.length) {
      var li = el("li", "plain-empty");
      if (container.classList.contains("check-list")) { li.appendChild(icon("check")); li.appendChild(el("span", null, NOT_FOUND)); }
      else li.textContent = NOT_FOUND;
      container.appendChild(li);
      return;
    }
    items.forEach(function (it) { container.appendChild(makeItem(it)); });
  }

  /* ---------- the answer ---------- */
  function plainAnswer(d) {
    var claims = arr(d.grounded_claims).map(function (c) { return noCites(c && c.text); }).filter(Boolean);
    if (d.mode === "grounded_answer" && claims.length) return claims.join(" ");
    var a = str(d.answer).trim();
    if ((d.model_status === "not_working" || d.model_status === "unchecked") && a.indexOf("\n\n") >= 0) a = a.slice(a.indexOf("\n\n") + 2);
    if (/^Retrieved \d+ modern/i.test(a) || /retrieval result, not a generated summary/i.test(a)) {
      var f = findings(d);
      var refs = arr(d.classical_refs).length;
      var bits = [];
      if (refs) bits.push(refs + " classical verse(s) on this topic are listed below.");
      if (f.length) bits.push("Modern research, in short: " + f[0]);
      a = bits.join(" ");
    }
    a = a.split("\n").map(noCites).filter(Boolean).join(" ");
    if (d.mode === "model" && a) a += " (General background, not checked against sources.)";
    return a || NOT_FOUND;
  }

  function findings(d) {
    return dedupe(arr(d.findings).map(function (f) { return noCites(f && f.text); }).filter(Boolean)).slice(0, MAX_FINDINGS);
  }

  /* ---------- research gaps in plain words ---------- */
  var GAP_WORDS = [
    [/randomi[sz]ed|controlled trial|meta-analysis|systematic review/i, "No strong study, such as a randomised trial, has tested this yet."],
    [/classical passage|classical verse/i, "No classical verse was found that explains this idea."],
    [/intervention|exposure/i, "The studies found do not clearly say what was given or tested."],
    [/outcome/i, "The studies found do not clearly report their results."],
    [/no modern study|research gap/i, "No modern study on this exact topic was found yet."],
    [/human/i, "Most of what was found was not tested in people."]
  ];
  // Notes about the search itself, not gaps in research.
  var NOT_A_GAP = /matched a word of the question|not shown|licence|not cleared|withheld|could not be reached|retriev(ed|al) (for|depth)|searched sources|index/i;

  function plainGaps(d) {
    if (!arr(d.sources).length && !arr(d.classical_refs).length) return [];
    var raw = arr(d.gaps).map(str).concat(arr(d.gap_candidates).map(function (c) { return str(c && c.statement); }));
    var out = [];
    raw.forEach(function (g) {
      g = g.trim();
      if (!g) return;
      for (var i = 0; i < GAP_WORDS.length; i++) {
        if (GAP_WORDS[i][0].test(g)) { out.push(GAP_WORDS[i][1]); return; }
      }
      if (!NOT_A_GAP.test(g) && g.length <= 160) out.push(noCites(g));
    });
    return dedupe(out).slice(0, MAX_GAPS);
  }

  /* ---------- the two cards ---------- */
  function renderAyurveda(question, d) {
    setText("ayuTitle", str(question).trim() || "Your question");
    setText("ayuSummary", plainAnswer(d));

    var box = byId("references");
    if (box) {
      Array.prototype.slice.call(box.children).forEach(function (n) { if (n.tagName !== "H3") box.removeChild(n); });
      var refs = arr(d.classical_refs).filter(function (r) { return r && str(r.text).trim(); }).slice(0, MAX_REFS);
      if (!refs.length) box.appendChild(el("p", "plain-empty", NOT_FOUND));
      refs.forEach(function (r) {
        var bq = el("blockquote", "plain-verse", str(r.text).trim());
        bq.setAttribute("lang", "sa");
        box.appendChild(bq);
        var label = [str(r.work), str(r.reference)].filter(Boolean).join(", ");
        var cite = el("cite", "plain-cite");
        var url = safeUrl(r.url);
        if (url) {
          var a = el("a", null, label);
          a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
          cite.appendChild(D.createTextNode("\u2014 "));
          cite.appendChild(a);
        } else {
          cite.textContent = "\u2014 " + label;
        }
        box.appendChild(cite);
      });
    }

    var list = q1("#ayurveda-view .dot-list");
    var seen = {}, order = [];
    arr(d.classical_refs).forEach(function (r) {
      if (!r) return;
      var key = str(r.work) || "Classical text";
      if (!seen[key]) { seen[key] = { n: 0, licence: str(r.licence), credit: noEmail(r.attribution) }; order.push(key); }
      seen[key].n += 1;
    });
    listOf(list, order, function (work) {
      var v = seen[work];
      var li = el("li");
      li.appendChild(el("strong", null, work + " (" + v.n + ")"));
      if (v.licence) li.appendChild(el("span", "plain-licence", " \u00b7 " + v.licence));
      if (v.credit) {
        var det = el("details", "plain-credits");
        det.appendChild(el("summary", null, "Credits"));
        det.appendChild(el("p", null, v.credit));
        li.appendChild(det);
      }
      return li;
    });
  }

  function renderResearch(d) {
    var f = findings(d), sources = arr(d.sources);
    var head = q1("#research-view .summary-copy h2");
    var lead = q1("#research-view .summary-copy p");
    if (head) head.textContent = "Contemporary research";
    // One short line here; the findings themselves are listed once, below.
    if (lead) lead.textContent = sources.length ? sources.length + (sources.length === 1 ? " study" : " studies") + " on this topic found. The main findings are listed below." : NOT_FOUND;

    // The list is a two-column grid (icon, text): each row needs its icon, or the text falls into the narrow icon column.
    listOf(q1("#research-view .check-list"), f, function (text) {
      var li = el("li");
      li.appendChild(icon("check"));
      li.appendChild(el("span", null, text));
      return li;
    });
    listOf(q1("#research-view .study-list"), sources.slice(0, MAX_STUDIES), function (s) {
      var li = el("li");
      li.appendChild(el("strong", null, [str(s.journal), s.year ? String(s.year) : ""].filter(Boolean).join(" \u00b7 ") || "Study"));
      li.appendChild(el("span", null, str(s.title)));
      var url = safeUrl(s.url);
      if (url) {
        var a = el("a", "plain-link", "Open study");
        a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
        li.appendChild(a);
      }
      return li;
    });
    var small = q1(".card-heading--research small");
    if (small) small.remove();
  }

  function renderTakeaway(d) {
    var a = plainAnswer(d);
    setText("takeawayText", a === NOT_FOUND ? NOT_FOUND : firstSentence(a));
  }

  function renderGaps(d) {
    var card = byId("research-gap");
    if (!card) return;
    var gaps = plainGaps(d);
    card.hidden = !gaps.length;
    var lit = byId("litGap");
    if (lit) lit.parentNode.removeChild(lit);   // the long literature-search block is not part of this view
    var ul = card.querySelector("ul");
    if (!ul) { ul = el("ul"); card.appendChild(ul); }
    ul.style.display = "";
    clear(ul);
    gaps.forEach(function (g) { ul.appendChild(el("li", null, g)); });
  }

  function apply(question, d) {
    var board = byId("lanes-board");
    if (board) { clear(board); board.hidden = true; }
    renderAyurveda(question, d);
    renderResearch(d);
    renderTakeaway(d);
    renderGaps(d);
  }

  var base = typeof W.fillCards === "function" ? W.fillCards : function () {};
  W.fillCards = function (question, answer, payload) {
    try { base.apply(this, arguments); } catch (e) { if (W.console && console.error) console.error("plain-layout: base fillCards failed", e); }
    if (!payload || typeof payload !== "object") return;
    try { apply(question, payload); } catch (e) { if (W.console && console.error) console.error("plain-layout failed", e); }
  };
  W.__plainLayout = { plainAnswer: plainAnswer, plainGaps: plainGaps, findings: findings };
})();
