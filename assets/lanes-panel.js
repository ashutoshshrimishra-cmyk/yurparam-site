/* lanes-panel.js
 * Two evidence lanes side by side, AyurParam's checked summary between them.
 *   left:   "Modern research"      studies: title, journal, year, study type, PMID/DOI, link, the retrieved sentence
  *   middle: "Answer"               only sentences that passed the check against the passages shown here, or the fixed notice
 *   right:  "Ayurveda (classical)" Sanskrit passage, work and verse reference, licence and attribution, link to the edition
 * Data comes from POST /api/chat (payload.sources, payload.classical_refs, payload.withheld_records, payload.lanes ...).
 * Rules kept here: records in the licence-review lane are listed as title, journal, year and link only, with their count;
 * their text is never shown. An empty lane says "Not found." and is hidden; nothing found at all shows one "Not found." line (never "no research exists").
 * All text from the payload is set with textContent; links are https only. Wraps window.fillCards.
 */
(function () {
  "use strict";
  var W = window, D = document;
  var DESIGN = {
    rct: "Randomised controlled trial", clinical_trial: "Clinical trial", trial_protocol: "Trial protocol", meta_analysis: "Meta-analysis",
    systematic_review: "Systematic review", review: "Review", observational: "Observational study", case_report: "Case report or series",
    commentary: "Commentary", methods: "Methods paper", correction_notice: "Correction notice", design_not_stated: "Study type not stated"
  };
  var MODES = ["retrieval_only", "grounded_answer", "research"];
  var NOT_FOUND = "Not found.";

  function arr(x) { return Array.isArray(x) ? x : []; }
  function str(x) { return x === null || x === undefined ? "" : String(x); }
  function clear(n) { while (n && n.firstChild) n.removeChild(n.firstChild); }
  function el(tag, cls, text) {
    var n = D.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null && text !== "") n.textContent = str(text);
    return n;
  }
  function add(parent) {
    for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]);
    return parent;
  }
  function safeUrl(u) { var t = str(u).trim(); return /^https:\/\//i.test(t) ? t : ""; }
  function link(href, text, cls) {
    var a = el("a", cls || "", text);
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }
  function pubmedUrl(pmid) { return /^\d+$/.test(str(pmid)) ? "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/" : ""; }
  function doiUrl(doi) { var d = str(doi).trim(); return d ? "https://doi.org/" + encodeURI(d.replace(/^https?:\/\/(dx\.)?doi\.org\//i, "")) : ""; }
  function studyUrl(s) { return safeUrl(s.url) || doiUrl(s.doi) || pubmedUrl(s.pmid); }
  function laneGap(line, lane) { return /classical/i.test(line) === (lane === "classical"); }
  function overallGap(line) { return /^No retrieved source covers the question|^The retrieved sources are related but cover only part/.test(line); }

  function head(title, count, note) {
    var h = el("header", "lane-head");
    add(h, el("h2", "", title), el("span", "lane-count", count));
    if (note) add(h, el("p", "lane-search", note));
    return h;
  }
  function searchedNote(lane) {
    return lane && lane.searched_as ? "Searched again as: “" + lane.searched_as + "”" : "";
  }
  function emptyLane(col) {
    add(col, el("p", "lane-empty", NOT_FOUND));
  }
  function notes(col, gaps) {
    if (!gaps.length) return;
    var ul = el("ul", "lane-notes");
    gaps.forEach(function (g) { add(ul, el("li", "", g)); });
    add(col, ul);
  }

  /* ---------- modern ---------- */
  function studyItem(s, findings) {
    var n = s.number;
    var li = el("li", "lane-item");
    li.setAttribute("data-lane-n", str(n));
    var url = studyUrl(s);
    var title = str(s.title) || "Untitled record";
    var line = el("div", "lane-line");
    add(line, el("span", "lane-num", "[" + n + "]"), url ? link(url, title, "lane-title") : el("span", "lane-title", title));
    add(li, line);
    var meta = [str(s.journal), s.year ? String(s.year) : "", DESIGN[s.study_type] || ""].filter(Boolean).join(" · ");
    if (meta) add(li, el("div", "lane-meta", meta));
    var ids = el("div", "lane-ids");
    if (str(s.pmid)) add(ids, pubmedUrl(s.pmid) ? link(pubmedUrl(s.pmid), "PMID " + s.pmid) : el("span", "", "PMID " + s.pmid));
    if (str(s.doi)) add(ids, doiUrl(s.doi) ? link(doiUrl(s.doi), "DOI " + s.doi) : el("span", "", "DOI " + s.doi));
    if (!url) add(ids, el("span", "lane-nolink", "no link available"));
    add(li, ids);
    var flags = el("div", "lane-flags");
    if (s.retracted) add(flags, el("span", "lane-flag lane-flag--warn", "Retracted per metadata"));
    if (s.preprint) add(flags, el("span", "lane-flag", "Preprint, not peer reviewed"));
    if (s.abstract_only) add(flags, el("span", "lane-flag", "Abstract only"));
    if (flags.firstChild) add(li, flags);
    findings.forEach(function (f) {
      add(li, add(el("blockquote", "lane-quote"), el("span", "", "“" + str(f.text) + "”"), el("cite", "", " quoted from [" + n + "]")));
    });
    return li;
  }

  function withheldBlock(w) {
    var box = el("details", "lane-withheld");
    box.open = true;
    add(box, el("summary", "", str(w.label) || (w.count + " records not displayed (licence review)")));
    var recs = arr(w.records);
    if (recs.length) {
      var ul = el("ul", "lane-withheld-list");
      recs.forEach(function (r) {
        var li = el("li", "");
        var url = studyUrl(r);
        var title = str(r.title) || "Untitled record";
        add(li, url ? link(url, title) : el("span", "", title));
        var meta = [str(r.journal), r.year ? String(r.year) : ""].filter(Boolean).join(" · ");
        if (meta) add(li, el("span", "lane-meta", " " + meta));
        add(ul, li);
      });
      add(box, ul);
    }
    add(box, el("p", "lane-foot", "Only title, journal, year and link are listed for these records. Their text is not shown."));
    return box;
  }

  function renderModern(col, d) {
    var sources = arr(d.sources);
    add(col, head("Modern research", sources.length + (sources.length === 1 ? " study" : " studies"), searchedNote(d.lanes && d.lanes.modern)));
    var gaps = arr(d.gaps).map(str).filter(function (g) { return laneGap(g, "modern") && !overallGap(g); });
    if (!sources.length) emptyLane(col);
    var byNumber = {};
    arr(d.findings).forEach(function (f) { if (f && typeof f.source === "number") (byNumber[f.source] = byNumber[f.source] || []).push(f); });
    if (sources.length) {
      var ol = el("ol", "lane-list");
      sources.forEach(function (s) { add(ol, studyItem(s, byNumber[s.number] || [])); });
      add(col, ol);
      notes(col, gaps);
    }
    if (d.withheld_records && d.withheld_records.count > 0) add(col, withheldBlock(d.withheld_records));
  }

  /* ---------- classical ---------- */
  function classicalItem(c, number) {
    var li = el("li", "lane-item");
    li.setAttribute("data-lane-n", str(number));
    var text = el("blockquote", "lane-sanskrit", str(c.text));
    text.setAttribute("lang", "sa");
    add(li, add(el("div", "lane-line"), el("span", "lane-num", "[" + number + "]"), text));
    var label = [str(c.work), str(c.reference)].filter(Boolean).join(" ") || "Classical passage";
    var url = safeUrl(c.url);
    var ref = el("div", "lane-ref");
    add(ref, url ? link(url, label, "lane-title") : el("span", "lane-title", label));
    if (!url) add(ref, el("span", "lane-nolink", "edition link not provided"));
    add(li, ref);
    var licence = el("div", "lane-licence");
    if (str(c.licence)) add(licence, el("span", "lane-flag", "Licence: " + c.licence));
    if (str(c.attribution)) add(licence, el("span", "lane-attribution", str(c.attribution)));
    if (licence.firstChild) add(li, licence);
    return li;
  }

  function renderClassical(col, d) {
    var refs = arr(d.classical_refs);
    var offset = arr(d.sources).length;
    add(col, head("Ayurveda (classical)", refs.length + (refs.length === 1 ? " passage" : " passages"), searchedNote(d.lanes && d.lanes.classical)));
    var gaps = arr(d.gaps).map(str).filter(function (g) { return laneGap(g, "classical"); });
    if (!refs.length) { emptyLane(col); return; }
    var ol = el("ol", "lane-list lane-list--classical");
    refs.forEach(function (c, i) { add(ol, classicalItem(c, offset + i + 1)); });
    add(col, ol);
    notes(col, gaps);
  }

  /* ---------- AyurParam summary (middle) ---------- */
  function citeButton(root, n) {
    var b = el("button", "lane-cite", "[" + n + "]");
    b.type = "button";
    b.setAttribute("aria-label", "Show source " + n);
    b.addEventListener("click", function () {
      var target = root.querySelector('[data-lane-n="' + n + '"]');
      if (!target) return;
      target.scrollIntoView({ block: "center", behavior: "smooth" });
      target.classList.add("is-picked");
      W.setTimeout(function () { target.classList.remove("is-picked"); }, 1600);
    });
    return b;
  }

  function renderSummary(col, d, root) {
    add(col, head("Answer", "", ""));
    var answer = str(d.answer);
    if (d.mode === "grounded_answer" && arr(d.grounded_claims).length) {
      arr(d.grounded_claims).forEach(function (c) {
        var p = el("p", "lane-claim");
        add(p, el("span", "", str(c.text).replace(/\s*\[\d+(?:\s*,\s*\d+)*\]/g, "") + " "));
        arr(c.sources).forEach(function (n) { add(p, citeButton(root, n)); });
        add(col, p);
      });
      add(col, el("p", "lane-foot", "Every sentence comes from the sources shown. Not medical advice."));
      return;
    }
    var parts = answer.split(/\n\n/);
    // The line that says the model was busy is for the logs, not the reader.
    if ((d.model_status === "not_working" || d.model_status === "unchecked") && parts.length > 1) answer = parts.slice(1).join("\n");
    if (answer) add(col, el("p", "lane-retrieval", answer));
    else add(col, el("p", "lane-empty", NOT_FOUND));
    add(col, el("p", "lane-foot", "Not medical advice."));
  }

  function render(question, d) {
    var root = D.getElementById("lanes-board");
    if (!root) return;
    clear(root);
    if (!d || typeof d !== "object" || MODES.indexOf(d.mode) < 0 || (d.emergency && d.emergency.is_emergency)) {
      root.hidden = true;
      return;
    }
    root.hidden = false;
    var hasModern = arr(d.sources).length > 0, hasClassical = arr(d.classical_refs).length > 0;
    // Nothing found and nothing written: one quiet line, no empty columns.
    if (!hasModern && !hasClassical && !(d.mode === "model" && str(d.answer).trim())) {
      add(root, el("p", "lane-empty", NOT_FOUND));
      return;
    }
    var grid = el("div", "lane-grid");
    var modern = el("section", "lane lane--modern");
    var middle = el("section", "lane lane--summary");
    var classical = el("section", "lane lane--classical");
    modern.setAttribute("aria-label", "Modern research");
    middle.setAttribute("aria-label", "Answer");
    classical.setAttribute("aria-label", "Ayurveda (classical)");
    renderSummary(middle, d, root);
    // Only a column that has something in it is shown.
    if (hasModern) renderModern(modern, d);
    if (hasClassical) renderClassical(classical, d);
    add(grid, hasModern ? modern : null, middle, hasClassical ? classical : null);
    add(root, grid);
  }

  var base = typeof W.fillCards === "function" ? W.fillCards : function () {};
  W.fillCards = function (question, answer, payload) {
    try { base.apply(this, arguments); } catch (e) { if (W.console && console.error) console.error("lanes-panel: base fillCards failed", e); }
    try { render(str(question).trim(), payload); } catch (e) { if (W.console && console.error) console.error("lanes-panel failed", e); }
  };
  W.__renderLanes = render;
})();
