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
 *     - one plain line, Key Research Findings (up to 5, deduplicated), Retrieved Studies (title, journal, year, link);
 *       nothing found -> the one line "Not found." and both blocks hidden
 *   Integrated Takeaway: the first sentence of the answer
 *   Research Gap & Future Directions: 2 or 3 plain, deduplicated lines; the card is hidden when there is nothing useful
 *
 * The three-column board above the cards is hidden. All text is set with textContent; links are https only.
 */
(function () {
  "use strict";
  var D = document, W = window;
  var NOT_FOUND = "Not found.";
  var WRITING_NOTE = "AyurParam is writing a simple explanation…";
  var UNCHECKED_NOTE = "(Written by AyurParam. Not medical advice.)";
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
  // Titles from journal records can carry markup such as <i>Prakriti</i> or &amp;: shown as plain text.
  function plainTitle(t) {
    return str(t).replace(/<[^>]*>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"')
      .replace(/&#39;|&apos;/g, "'").replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim();
  }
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
    // AyurParam's own text that the sentence check could not match word for word: shown, with a plain label.
    if (d.model_status === "unchecked" && str(d.model_text).trim()) {
      return noCites(d.model_text).split("\n").map(function (l) { return l.trim(); }).filter(Boolean).join(" ") + " " + UNCHECKED_NOTE;
    }
    var a = str(d.answer).trim();
    if ((d.model_status === "not_working" || d.model_status === "unchecked") && a.indexOf("\n\n") >= 0) a = a.slice(a.indexOf("\n\n") + 2);
    if (/^Retrieved \d+ modern/i.test(a) || /retrieval result, not a generated summary/i.test(a)) {
      var f = findings(d);
      var refs = arr(d.classical_refs).length;
      var bits = [];
      // The server's plain line about the verses (built from the words they use); else just how many there are.
      if (str(d.verse_summary).trim()) bits.push(str(d.verse_summary).trim());
      else if (refs) bits.push(refs + (refs === 1 ? " classical verse on this topic is" : " classical verses on this topic are") + " listed below.");
      var n = arr(d.sources).length || f.length;
      if (n) bits.push("Modern research: " + n + (n === 1 ? " study" : " studies") + " on this topic found; see the list below.");
      else bits.push("Modern research: no study on this topic was found.");
      a = bits.join(" ");
    }
    // Lines meant for the developer, never for the reader.
    a = a.split("\n").filter(function (line) { return !/^Ask again in a minute/i.test(line.trim()); }).join("\n");
    a = a.split("\n").map(noCites).filter(Boolean).join(" ");
    if (d.mode === "model" && a) a += " (General background, not checked against sources.)";
    var nothing = !arr(d.sources).length && !arr(d.classical_refs).length;
    if (d.summary_pending && nothing) return WRITING_NOTE;   // no "Not found." while AyurParam is still writing
    if (d.summary_pending && a) a += " " + WRITING_NOTE;
    return a || (d.summary_pending ? WRITING_NOTE : NOT_FOUND);
  }

  // A sentence quoted from a case report ("Case 3: The patient reported ...") is not shown as a finding.
  var CASE_TEXT = /^\W*(case\s*\d*\s*[:.-]|the patient|a patient|patient (was|had|reported|presented))|\b(he|she) (reported|presented|complained)\b/i;
  function findings(d) {
    return dedupe(arr(d.findings).map(function (f) { return plainTitle(noCites(f && f.text)); })
      .filter(function (t) { return t && !CASE_TEXT.test(t); })).slice(0, MAX_FINDINGS);
  }

  /* ---------- research gaps in plain words ---------- */
  var GAP_WORDS = [
    [/randomi[sz]ed|controlled trial|meta-analysis|systematic review/i, "No strong study, such as a randomised trial, has tested this yet.", "studies"],
    [/^no classical (passage|verse)/i, "No classical verse was found that explains this idea.", "classical"],
    [/intervention|exposure/i, "The studies found do not clearly say what was given or tested.", "studies"],
    [/outcome/i, "The studies found do not clearly report their results.", "studies"],
    [/no modern study|research gap/i, "No modern study on this exact topic was found yet."],
    [/human/i, "Most of what was found was not tested in people.", "studies"]
  ];
  // Notes about the search itself, not gaps in research.
  var NOT_A_GAP = /matched a word of the question|not shown|licence|not cleared|withheld|could not be reached|retriev(ed|al) (for|depth)|searched sources|index/i;

  // A gap line must not contradict the page: no "no classical verse" line when verses are shown, and no line about the
  // quality of studies when no study is shown (then one line says that no study was found).
  // Under an active filter this renderer is handed a filtered copy (assets/filters.js builds it), while d.gaps and
  // d.gap_candidates still describe every retrieved record. Judging "was anything found?" from that copy made the card
  // state "No modern study on this exact topic was found yet." for a question whose studies the reader had merely
  // filtered out, and hid the card altogether once a filter emptied both lists. So the guard counts what the search
  // retrieved. It only ever widens the count, never narrows it: keeping a gap line is harmless, inventing "nothing
  // found" is not.
  function retrievedCount(d, key) {
    var shown = arr(d[key]).length;
    var whole = W.__lastResearch;
    var all = whole && whole !== d ? arr(whole[key]).length : 0;
    return all > shown ? all : shown;
  }

  function plainGaps(d) {
    var hasStudies = retrievedCount(d, "sources") > 0, hasVerses = retrievedCount(d, "classical_refs") > 0;
    if (!hasStudies && !hasVerses) return [];
    var raw = arr(d.gaps).map(str).concat(arr(d.gap_candidates).map(function (c) { return str(c && c.statement); }));
    var out = [];
    raw.forEach(function (g) {
      g = g.trim();
      if (!g) return;
      for (var i = 0; i < GAP_WORDS.length; i++) {
        if (GAP_WORDS[i][0].test(g)) {
          var about = GAP_WORDS[i][2];
          if (about === "classical" && hasVerses) return;
          if (about === "studies" && !hasStudies) return;
          out.push(GAP_WORDS[i][1]);
          return;
        }
      }
      if (/classical/i.test(g) && hasVerses && /^no |not (found|retrieved)/i.test(g)) return;
      if (!NOT_A_GAP.test(g) && g.length <= 160) out.push(noCites(g));
    });
    if (!hasStudies) out.unshift("No modern study on this exact topic was found yet.");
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
    // With no verse, one "Not found." under Classical References is enough: the "sources used" block is hidden.
    var usedBlock = list && list.closest ? list.closest(".detail-block") : null;
    if (usedBlock) usedBlock.hidden = !arr(d.classical_refs).length;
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
    if (lead) lead.textContent = sources.length ? sources.length + (sources.length === 1 ? " study" : " studies") + " on this topic found." + (f.length ? " The main findings are listed below." : " Their titles are listed below.") : NOT_FOUND;
    // Nothing found: the one "Not found." line above is all; the findings and studies blocks are hidden, so no empty
    // numbered item and no squeezed text. Studies without findings: only the findings block is hidden.
    var grid = q1("#research-view .detail-grid--research");
    if (grid) grid.hidden = !sources.length;
    var findBlock = q1("#research-view .check-list");
    findBlock = findBlock && findBlock.closest ? findBlock.closest(".detail-block") : null;
    if (findBlock) findBlock.hidden = !f.length;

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
      li.appendChild(el("span", null, plainTitle(s.title)));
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
    setText("takeawayText", a === NOT_FOUND || a === WRITING_NOTE ? NOT_FOUND : firstSentence(a));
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
