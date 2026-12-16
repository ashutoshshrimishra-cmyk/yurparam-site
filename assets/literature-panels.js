/* literature-panels.js
 * Literature Search Coverage, categorised retrieved studies, search log, and the redesigned
 * "Research Gap & Future Directions" section. Data comes from POST /api/literature (rules and database
 * metadata only; no abstract text, no language model). Wraps window.fillCards after live-panels.js.
 *
 * Fixed rules shown to the reader:
 *  - gaps are candidates from retrieved records, and directions are potential directions (labels come from the payload);
 *  - nothing is inferred while the search coverage is not adequate;
 *  - "not found in the searched sources" never means "no research exists".
 * All text from the payload is set with textContent. Links are https only.
 */
(function () {
  "use strict";
  var W = window, D = document;
  var ENDPOINT = "/api/literature", POLL_MS = 1500, MAX_POLLS = 40, BUSY_MS = 30000;
  var PAGE = 50;
  var ROLE_LABEL = {
    ayurvedic_name: "Ayurvedic names", research_keyword: "Research keywords", formulation: "Formulations",
    contemporary: "Contemporary terms", lexicon_expansion: "Expanded from the lexicon", free_text: "Words of the question"
  };
  var ROLE_ORDER = ["ayurvedic_name", "research_keyword", "formulation", "contemporary", "lexicon_expansion", "free_text"];
  var DESIGN = {
    rct: "Randomised controlled trial", clinical_trial: "Clinical trial", trial_protocol: "Trial protocol", meta_analysis: "Meta-analysis",
    systematic_review: "Systematic review", review: "Review", observational: "Observational study", case_report: "Case report or series",
    commentary: "Commentary", methods: "Methods paper", correction_notice: "Correction notice", design_not_stated: "Study type not stated"
  };
  var POP = { human: "Human", animal_or_lab: "Animal or laboratory", not_determined: "Population not stated" };
  var STATUS_TEXT = { ok: "Read", partial: "Partly read", error: "Failed" };
  var STATE = { run: 0, timer: null, payload: null, chat: null, question: "", shown: {}, openCards: {}, openDetails: {}, refsShown: PAGE, logOpen: false, note: "" };
  var NO_GAP = "No research gap was derived for this question.";
  var NO_GAP_NOTE = "This means the rules found none in the retrieved records. It was not found in the searched sources; that does not mean no research exists.";

  function byId(id) { return D.getElementById(id); }
  function q1(sel, root) { return (root || D).querySelector(sel); }
  function arr(x) { return Array.isArray(x) ? x : []; }
  function str(x) { return x === null || x === undefined ? "" : String(x); }
  function num(x) { return typeof x === "number" && isFinite(x) ? x : 0; }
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
  function recordUrl(r) {
    var u = safeUrl(r.url);
    if (u) return u;
    if (r.doi) return "https://doi.org/" + encodeURI(str(r.doi));
    if (/^\d+$/.test(str(r.pmid))) return "https://pubmed.ncbi.nlm.nih.gov/" + r.pmid + "/";
    return "";
  }
  function chip(text, cls) { return el("span", "lit-chip" + (cls ? " " + cls : ""), text); }
  function pct(share) { return Math.round(num(share) * 100) + "%"; }

  /* ---------- records ---------- */
  function recordItem(r, compact) {
    var li = el("li", "lit-rec");
    var url = recordUrl(r), title = str(r.title) || "(untitled record)";
    if (url) {
      var a = el("a", "lit-rec-title", title);
      a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
      li.appendChild(a);
    } else li.appendChild(el("span", "lit-rec-title", title));
    var meta = [r.journal, r.year ? String(r.year) : "year not stated", DESIGN[r.study_type] || "", POP[r.population] && r.population !== "not_determined" ? POP[r.population] : ""]
      .filter(Boolean).join(" · ");
    li.appendChild(el("div", "lit-meta", meta));
    if (!compact) {
      var tags = el("div", "lit-tags");
      arr(r.sources).forEach(function (s) { tags.appendChild(chip(s, "lit-chip--src")); });
      arr(r.matched_terms).slice(0, 4).forEach(function (t) { tags.appendChild(chip(t, "lit-chip--term")); });
      tags.appendChild(chip(r.match_in === "title" ? "term in title" : "mentioned in abstract", "lit-chip--where"));
      li.appendChild(tags);
    }
    return li;
  }

  /* ---------- coverage ---------- */
  function statusPill(label, level) { return el("span", "lit-pill lit-pill--" + level, label); }
  function statBox(value, label, hint) {
    var b = el("div", "lit-stat");
    add(b, el("strong", null, value), el("span", null, label));
    if (hint) b.appendChild(el("small", null, hint));
    return b;
  }

  function termsBlock(plan) {
    var wrap = el("div", "lit-terms");
    wrap.appendChild(el("h4", null, "Search terms used"));
    var groups = {};
    arr(plan.terms).forEach(function (t) {
      if (t.role === "guard") return;
      (groups[t.role] = groups[t.role] || []).push(t);
    });
    var any = false;
    ROLE_ORDER.forEach(function (role) {
      var list = groups[role];
      if (!list || !list.length) return;
      any = true;
      var row = el("div", "lit-term-row");
      row.appendChild(el("span", "lit-term-role", (ROLE_LABEL[role] || role) + ":"));
      var seen = {};
      list.forEach(function (t) {
        var key = str(t.text).toLowerCase();
        if (seen[key]) return;
        seen[key] = true;
        row.appendChild(chip(t.text, t.status === "approved" ? "lit-chip--approved" : "lit-chip--proposed"));
      });
      wrap.appendChild(row);
    });
    if (!any) wrap.appendChild(el("p", "lit-sub", "No search terms were recorded."));
    var cptx = arr(plan.context_terms);
    if (cptx.length) wrap.appendChild(el("p", "lit-sub", "Topic words that a record must also contain to count as a core record: " + cptx.join(", ") + "."));
    if (num(plan.spelling_variant_count)) wrap.appendChild(el("p", "lit-sub", num(plan.spelling_variant_count) + " spelling variant(s) of the terms were searched as well."));
    wrap.appendChild(el("p", "lit-sub", "Vocabulary: " + (str(plan.vocabulary) || "starter") + ". Terms with a yellow background are proposed and have not been reviewed by an expert."));
    return wrap;
  }

  function databasesTable(d) {
    var t = el("table", "lit-table");
    var head = el("tr");
    ["Database", "Queries", "Records read", "Hits reported", "Status"].forEach(function (h) { head.appendChild(el("th", null, h)); });
    add(t, add(el("thead"), head));
    var body = el("tbody");
    arr(d.databases).forEach(function (db) {
      var tr = el("tr");
      var hits = db.source === "crossref" ? "not meaningful (similarity ranking)" : str(db.hits_reported);
      [db.name, num(db.queries), num(db.records_returned), hits, (STATUS_TEXT[db.status] || "") + (db.error ? " (" + str(db.error).slice(0, 60) + ")" : "")]
        .forEach(function (v) { tr.appendChild(el("td", null, v)); });
      body.appendChild(tr);
    });
    t.appendChild(body);
    var wrap = el("div", "lit-table-wrap");
    wrap.appendChild(t);
    return wrap;
  }

  function stepper(workflow) {
    var ol = el("ol", "lit-steps");
    arr(workflow).forEach(function (s) {
      var li = el("li", "lit-step lit-step--" + str(s.state));
      add(li, el("strong", null, s.label), el("small", null, s.detail));
      ol.appendChild(li);
    });
    return ol;
  }

  function renderCoverage(d) {
    var cov = d.coverage || {}, c = d.counts || {};
    var level = cov.status === "adequate" ? "ok" : (cov.status === "limited" ? "warn" : "bad");
    var sec = el("section", "lit-card lit-coverage");
    var head = el("header", "lit-head");
    add(head, el("h3", null, "Literature Search Coverage"), statusPill(str(cov.label), level));
    sec.appendChild(head);
    sec.appendChild(el("p", "lit-sub", "Search for: " + str(d.question)));
    if (d.pending) sec.appendChild(el("p", "lit-live", "Still searching some databases. This page updates by itself; gaps are withheld until the search is complete."));
    var stats = el("div", "lit-stats");
    add(stats,
      statBox(num(c.retrieved), "records retrieved", "all databases, before de-duplication"),
      statBox(num(c.unique), "unique publications", "after merging by DOI, PMID or title"),
      statBox(num(c.relevant), "relevant publications", "after relevance filtering"),
      statBox(num(c.core), "core records", "about the practice and matching every topic word"));
    sec.appendChild(stats);
    sec.appendChild(termsBlock(d.plan || {}));
    var dbs = el("div", "lit-block");
    add(dbs, el("h4", null, "Databases searched"), databasesTable(d));
    sec.appendChild(dbs);
    var crit = el("div", "lit-block");
    crit.appendChild(el("h4", null, "Coverage checks before gap analysis"));
    var ul = el("ul", "lit-criteria");
    arr(cov.criteria).forEach(function (k) {
      var li = el("li", k.met ? "is-met" : "is-unmet");
      add(li, el("span", "lit-tick", k.met ? "✓" : "✗"), el("span", null, str(k.text) + " "), el("small", null, str(k.detail)));
      ul.appendChild(li);
    });
    crit.appendChild(ul);
    if (cov.status !== "adequate" && arr(cov.reasons).length) {
      var need = el("p", "lit-need", "Needs expansion: " + arr(cov.reasons).join(" "));
      crit.appendChild(need);
    }
    sec.appendChild(crit);
    var ga = d.gap_analysis || {};
    sec.appendChild(stepper(ga.workflow));
    sec.appendChild(el("p", "lit-disclaimer", str(cov.disclaimer)));
    sec.appendChild(el("p", "lit-sub", "Relevance and categories are rules over titles and abstracts"
      + (d.semantic && d.semantic.used ? ", re-ranked with the index embedder (" + str(d.semantic.name) + ")" : "") + ". Thresholds are not calibrated."));
    return sec;
  }

  /* ---------- categorised studies and search log ---------- */
  function renderStudies(d) {
    var sec = el("section", "lit-card lit-studies");
    var c = d.counts || {};
    var head = el("header", "lit-head");
    add(head, el("h3", null, "Retrieved studies by category"));
    sec.appendChild(head);
    var years = c.year_min && c.year_max ? " · publication years " + c.year_min + "–" + c.year_max : "";
    sec.appendChild(el("p", "lit-sub", num(c.relevant) + " relevant publications from " + arr(d.databases).filter(function (x) { return num(x.records_returned) > 0; }).length
      + " databases" + years + ". " + num(c.in_title) + " have a search term in the title; the others mention it in the abstract."));
    arr(d.categories).forEach(function (cat) {
      var rows = arr(d.records).filter(function (r) { return r.category === cat.id; });
      var block = el("div", "lit-cat");
      var h = el("h4", null, cat.label + " (" + num(cat.count) + ")");
      block.appendChild(h);
      if (cat.note) block.appendChild(el("p", "lit-sub", cat.note));
      if (!rows.length) {
        block.appendChild(el("p", "lit-sub", num(cat.count) ? "These records are counted but not listed here." : "No record was retrieved in this category from the searched sources. This is not proof that no research exists."));
        sec.appendChild(block);
        return;
      }
      var shown = STATE.shown[cat.id] || num(d.initial_per_category) || 10;
      var ul = el("ul", "lit-list");
      rows.slice(0, shown).forEach(function (r) { ul.appendChild(recordItem(r, false)); });
      block.appendChild(ul);
      if (rows.length > shown) {
        var more = el("button", "lit-btn", "Show all " + rows.length + " listed studies");
        more.type = "button";
        more.addEventListener("click", function () { STATE.shown[cat.id] = rows.length; rerender(); });
        block.appendChild(more);
      } else if (shown > (num(d.initial_per_category) || 10) && rows.length > (num(d.initial_per_category) || 10)) {
        var less = el("button", "lit-btn lit-btn--ghost", "Show fewer");
        less.type = "button";
        less.addEventListener("click", function () { STATE.shown[cat.id] = 0; rerender(); });
        block.appendChild(less);
      }
      if (num(cat.count) > rows.length) block.appendChild(el("p", "lit-sub", "Listing " + rows.length + " of " + num(cat.count) + "; the rest are counted but not listed."));
      sec.appendChild(block);
    });
    var log = el("details", "lit-details");
    log.open = !!STATE.logOpen;
    log.addEventListener("toggle", function () { STATE.logOpen = log.open; });
    log.appendChild(el("summary", null, "Search log: exact queries (" + arr(d.queries).length + ")"));
    var lt = el("table", "lit-table");
    var hr = el("tr");
    ["Database", "Query", "Records read", "Hits", "Pages", "Status"].forEach(function (x) { hr.appendChild(el("th", null, x)); });
    add(lt, add(el("thead"), hr));
    var lb = el("tbody");
    arr(d.queries).forEach(function (qr) {
      var tr = el("tr");
      var hits = qr.database === "Crossref" ? "n/a" : str(qr.hits_reported);
      [qr.database, str(qr.label) + ": " + str(qr.text), num(qr.records_returned), hits, num(qr.pages_read), STATUS_TEXT[qr.status] || ""]
        .forEach(function (v, i) { var td = el("td", i === 1 ? "lit-code" : null, v); tr.appendChild(td); });
      lb.appendChild(tr);
    });
    lt.appendChild(lb);
    var wrap = el("div", "lit-table-wrap");
    wrap.appendChild(lt);
    log.appendChild(wrap);
    log.appendChild(el("p", "lit-sub", "Records read are limited to a few result pages per query; the hit total is the number the database reports for that query."));
    sec.appendChild(log);
    return sec;
  }

  /* ---------- gap analysis (four outputs + opportunity cards) ---------- */
  function details(key, title, open) {
    var dt = el("details", "lit-details lit-details--section");
    dt.open = key in STATE.openDetails ? STATE.openDetails[key] : !!open;
    dt.addEventListener("toggle", function () { STATE.openDetails[key] = dt.open; });
    dt.appendChild(el("summary", null, title));
    return dt;
  }
  function barRow(label, count, share) {
    var row = el("div", "lit-bar");
    var track = el("span", "lit-bar-track");
    var fill = el("span", "lit-bar-fill");
    fill.style.width = Math.max(2, Math.round(num(share) * 100)) + "%";
    track.appendChild(fill);
    add(row, el("span", "lit-bar-label", label), track, el("span", "lit-bar-count", count + " (" + pct(share) + ")"));
    return row;
  }

  function landscapeBlock(L) {
    var dt = details("landscape", "1. Evidence Landscape (what the retrieved records contain)", true);
    dt.appendChild(el("p", "lit-sub", num(L.records_core) + " core records of " + num(L.records_relevant) + " relevant. " + str(L.note)));
    var grid = el("div", "lit-two");
    var a = el("div");
    a.appendChild(el("h5", null, "Study designs"));
    arr(L.designs).forEach(function (x) { a.appendChild(barRow(x.label, num(x.count), x.share)); });
    var b = el("div");
    b.appendChild(el("h5", null, "Populations"));
    arr(L.populations).forEach(function (x) { b.appendChild(barRow(x.label, num(x.count), x.share)); });
    add(grid, a, b);
    dt.appendChild(grid);
    var yrs = L.years || {};
    var hist = arr(yrs.histogram);
    if (hist.length) {
      dt.appendChild(el("h5", null, "Publication years " + str(yrs.first) + "–" + str(yrs.latest) + " (" + num(yrs.last_n_count) + " in the last " + num(yrs.last_n_years) + " years of the set)"));
      var max = hist.reduce(function (m, x) { return Math.max(m, num(x.count)); }, 1);
      var chart = el("div", "lit-years");
      hist.forEach(function (x) {
        var col = el("span", "lit-year");
        col.title = x.year + ": " + num(x.count);
        var bar = el("i");
        bar.style.height = Math.max(4, Math.round(num(x.count) / max * 100)) + "%";
        col.appendChild(bar);
        chart.appendChild(col);
      });
      dt.appendChild(chart);
    }
    var themes = arr(L.themes);
    if (themes.length) {
      dt.appendChild(el("h5", null, "Themes (MeSH headings and matched search terms)"));
      var tw = el("div", "lit-tags");
      themes.forEach(function (t) { tw.appendChild(chip(t.label + " · " + num(t.count), "lit-chip--term")); });
      dt.appendChild(tw);
    }
    var oc = arr(L.outcomes).filter(function (o) { return num(o.assessed) > 0; });
    if (oc.length) {
      dt.appendChild(el("h5", null, "Outcomes and regimens mentioned (records with an abstract)"));
      oc.forEach(function (o) { dt.appendChild(barRow(o.label, num(o.count) + " of " + num(o.assessed), o.share)); });
    }
    return dt;
  }

  function statusBadge(status, text) { return el("span", "lit-badge lit-badge--" + str(status), text); }

  function gapsBlock(ga) {
    var dt = details("gaps", "2. Research Gaps (candidates from the retrieved records)", true);
    dt.appendChild(el("p", "lit-sub", str(ga.labels && ga.labels.candidate)));
    var ul = el("ul", "lit-gaplist");
    arr(ga.categories).forEach(function (cat) {
      var li = el("li", "lit-gaprow");
      var head = el("div", "lit-gaprow-head");
      add(head, el("strong", null, cat.label), statusBadge(cat.status, cat.status_text));
      li.appendChild(head);
      var cards = arr(ga.opportunity_cards).filter(function (c) { return c.category === cat.id; });
      cards.forEach(function (c) {
        var btn = el("button", "lit-link", c.title);
        btn.type = "button";
        btn.addEventListener("click", function () { STATE.openCards[c.id] = true; rerender(); var t = byId("lit-card-" + c.id); if (t && t.scrollIntoView) t.scrollIntoView({ block: "nearest", behavior: "smooth" }); });
        li.appendChild(btn);
      });
      if (cat.status === "not_assessable") arr(cat.checks).filter(function (k) { return k.reason; }).forEach(function (k) { li.appendChild(el("small", null, k.reason)); });
      ul.appendChild(li);
    });
    dt.appendChild(ul);
    return dt;
  }

  function directionsBlock(ga) {
    var dt = details("directions", "3. Future Research Directions", true);
    dt.appendChild(el("p", "lit-sub", str(ga.labels && ga.labels.potential)));
    var list = arr(ga.future_directions);
    if (!list.length) dt.appendChild(el("p", "lit-sub", ga.enabled ? "No candidate gap was found, so no direction is suggested." : "Withheld until the search coverage is adequate."));
    list.forEach(function (f) {
      var item = el("div", "lit-direction");
      add(item, el("strong", null, f.title), el("p", null, f.question));
      var dl = el("dl");
      [["Suggested design", f.design], ["Population", f.population], ["Measurable outcomes", f.outcomes]].forEach(function (p) { add(dl, el("dt", null, p[0]), el("dd", null, p[1])); });
      item.appendChild(dl);
      dt.appendChild(item);
    });
    return dt;
  }

  function confidenceBlock(ga) {
    var dt = details("confidence", "4. Evidence Confidence", true);
    var ec = ga.evidence_confidence || {}, o = ec.overall || {};
    var level = { well_supported: "ok", limited: "warn", preliminary: "warn", insufficient: "bad" }[o.level] || "bad";
    var head = el("div", "lit-conf");
    add(head, statusPill(str(o.label), level), el("span", null, str(o.reason)));
    dt.appendChild(head);
    var names = { direct: "Direct", formulation: "Formulation", related_contemporary: "Related contemporary" };
    var by = ec.by_category || {};
    var row = el("div", "lit-tags");
    Object.keys(by).forEach(function (k) { if (by[k]) row.appendChild(chip((names[k] || k) + ": " + str(by[k].label), "lit-chip--term")); });
    dt.appendChild(row);
    dt.appendChild(el("p", "lit-sub", str(ec.note)));
    return dt;
  }

  function oppCard(c, ga) {
    var open = !!STATE.openCards[c.id];
    var box = el("article", "lit-opp" + (open ? " is-open" : ""));
    box.id = "lit-card-" + c.id;
    var btn = el("button", "lit-opp-head");
    btn.type = "button";
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    add(btn, el("span", "lit-opp-cat", c.category_label), el("strong", null, c.title), el("small", null, "Candidate · click to " + (open ? "close" : "open")));
    btn.addEventListener("click", function () { STATE.openCards[c.id] = !STATE.openCards[c.id]; rerender(); });
    box.appendChild(btn);
    if (!open) return box;
    var body = el("div", "lit-opp-body");
    function section(title, content) { var s = el("div", "lit-opp-sec"); s.appendChild(el("h5", null, title)); s.appendChild(content); body.appendChild(s); }
    section("Gap", el("p", null, c.statement));
    var ev = c.evidence || {}, evBox = el("div");
    evBox.appendChild(el("p", null, str(ev.basis)));
    if (ev.detail) evBox.appendChild(el("p", null, str(ev.detail)));
    evBox.appendChild(el("p", "lit-sub", num(ev.supporting_count) + " supporting record(s). " + str(ev.support_note)));
    var ul = el("ul", "lit-list");
    arr(ev.supporting).forEach(function (r) {
      var li = recordItem(r, true);
      if (r.note) li.appendChild(chip(r.note, "lit-chip--where"));
      ul.appendChild(li);
    });
    evBox.appendChild(ul);
    if (num(ev.supporting_count) > arr(ev.supporting).length) evBox.appendChild(el("p", "lit-sub", "Showing " + arr(ev.supporting).length + " of " + num(ev.supporting_count) + "."));
    section("Supporting evidence from the retrieved records", evBox);
    section("Rationale", el("p", null, c.rationale));
    var dir = c.direction || {};
    section("Possible research question", el("p", null, dir.question));
    var m = el("dl");
    [["Study design", dir.design], ["Population", dir.population], ["Measurable outcomes", dir.outcomes]].forEach(function (p) { add(m, el("dt", null, p[0]), el("dd", null, p[1])); });
    section("Suggested methodology", m);
    body.appendChild(el("p", "lit-label", str(dir.label)));
    body.appendChild(el("p", "lit-sub", str(c.limits)));
    box.appendChild(body);
    return box;
  }

  /* ---------- fallback: gaps from the records retrieved for the answer (chat payload) ---------- */
  function hasGapAnalysis(d) { return !!d && !!d.gap_analysis && typeof d.gap_analysis === "object" && !Array.isArray(d.gap_analysis); }

  function chatGapItems(chat) {
    var items = [];
    arr(chat && chat.gaps).forEach(function (g) { var text = str(g).trim(); if (text) items.push({ text: text, basis: "" }); });
    arr(chat && chat.gap_candidates).forEach(function (c) {
      var text = c && str(c.statement).trim();
      if (!text) return;
      var n = arr(c.evidence_ids).length, basis = str(c.basis_note).trim();
      items.push({ text: text, basis: basis || (n ? "Based on " + n + " retrieved record(s)." : "") });
    });
    return items;
  }

  function renderFallbackGaps(chat) {
    var root = el("div", "lit-gap lit-gap--fallback");
    root.appendChild(el("p", "lit-sub", "These gaps come from the records retrieved for this answer, not from the literature search. They are candidates from rules: no expert has reviewed them, and any threshold behind them is uncalibrated."));
    var items = chatGapItems(chat);
    if (!items.length) {
      root.appendChild(el("p", "lit-withheld", NO_GAP));
      root.appendChild(el("p", "lit-sub", NO_GAP_NOTE));
      return root;
    }
    var ul = el("ul", "lit-list");
    items.slice(0, 8).forEach(function (it) {
      var li = el("li", "lit-rec");
      add(li, chip("Candidate", "lit-chip--term"), el("span", null, " " + it.text));
      if (it.basis) li.appendChild(el("div", "lit-sub", it.basis));
      ul.appendChild(li);
    });
    root.appendChild(ul);
    return root;
  }

  function renderGapSection(d) {
    var ga = d.gap_analysis || {}, cov = d.coverage || {};
    var root = el("div", "lit-gap");
    var level = cov.status === "adequate" ? "ok" : (cov.status === "limited" ? "warn" : "bad");
    var top = el("div", "lit-gap-top");
    add(top, el("span", null, "Search coverage:"), statusPill(str(cov.label), level));
    root.appendChild(top);
    if (d.pending) root.appendChild(el("p", "lit-live", "The literature search is still running. This section refreshes by itself."));
    if (!ga.enabled) root.appendChild(el("p", "lit-withheld", str(ga.withheld_note) || "Research gap analysis is withheld until the search coverage is adequate."));
    else root.appendChild(el("p", "lit-sub", "Based on " + num(ga.evidence_landscape && ga.evidence_landscape.records_core) + " core records retrieved from the searched sources. " + str(ga.labels && ga.labels.absence)));
    if (ga.evidence_landscape) root.appendChild(landscapeBlock(ga.evidence_landscape));
    root.appendChild(gapsBlock(ga));
    root.appendChild(directionsBlock(ga));
    root.appendChild(confidenceBlock(ga));
    var notes = arr(ga.reporting_notes);
    if (notes.length) {
      var nd = details("notes", "Not reported in the abstract, and retrieval depth (not research gaps)", false);
      var ul = el("ul", "lit-notes");
      notes.forEach(function (n) { ul.appendChild(el("li", null, n.text)); });
      nd.appendChild(ul);
      root.appendChild(nd);
    }
    var cards = arr(ga.opportunity_cards);
    if (cards.length) {
      var wrap = el("div", "lit-opps");
      wrap.appendChild(el("h4", null, "Research Opportunity Cards"));
      wrap.appendChild(el("p", "lit-sub", str(ga.labels && ga.labels.potential)));
      cards.forEach(function (c) { wrap.appendChild(oppCard(c, ga)); });
      root.appendChild(wrap);
    }
    return root;
  }

  /* ---------- evidence map and references additions ---------- */
  function renderEvidenceAddon(d) {
    var ga = d.gap_analysis || {};
    var sec = el("section", "lit-card lit-evmap");
    sec.appendChild(add(el("header", "lit-head"), el("h3", null, "Evidence map: workflow and gap checks")));
    sec.appendChild(stepper(ga.workflow));
    var ul = el("ul", "lit-gaplist");
    arr(ga.categories).forEach(function (cat) {
      var li = el("li", "lit-gaprow");
      add(li, add(el("div", "lit-gaprow-head"), el("strong", null, cat.label), statusBadge(cat.status, cat.status_text)));
      ul.appendChild(li);
    });
    sec.appendChild(ul);
    var L = ga.evidence_landscape;
    if (L && L.by_database) {
      var names = Object.keys(L.by_database);
      if (names.length) {
        sec.appendChild(el("h5", null, "Relevant records per database (a record can appear in several)"));
        var total = Math.max(1, num(L.records_relevant));
        names.forEach(function (n) { sec.appendChild(barRow(n, num(L.by_database[n]), num(L.by_database[n]) / total)); });
      }
    }
    return sec;
  }

  function renderRefsAddon(d) {
    var rows = arr(d.records);
    var sec = el("article", "reference-paper-card lit-refs");
    sec.appendChild(el("span", "reference-type reference-type--official", "Retrieved literature"));
    sec.appendChild(el("h2", null, "All retrieved publications (" + rows.length + " listed of " + num(d.counts && d.counts.relevant) + " relevant)"));
    sec.appendChild(el("p", null, "Titles, journals, years and links only. Abstract text is not shown."));
    var ul = el("ul", "lit-list");
    rows.slice(0, STATE.refsShown).forEach(function (r) { ul.appendChild(recordItem(r, false)); });
    sec.appendChild(ul);
    if (rows.length > STATE.refsShown) {
      var more = el("button", "lit-btn", "Show " + Math.min(PAGE, rows.length - STATE.refsShown) + " more");
      more.type = "button";
      more.addEventListener("click", function () { STATE.refsShown += PAGE; rerender(); });
      sec.appendChild(more);
    }
    return sec;
  }

  /* ---------- mounting ---------- */
  function mount(id, parent, before, cls) {
    var n = byId(id);
    if (!n && parent) {
      n = el("div", cls || "lit-mount");
      n.id = id;
      if (before && before.parentNode === parent) parent.insertBefore(n, before); else parent.appendChild(n);
    }
    return n;
  }

  function targets() {
    var research = byId("panel-research"), evidence = byId("panel-evidence"), gapCard = byId("research-gap"), refs = q1("#panel-references .reference-panel");
    return {
      studies: research ? mount("litRoot", research, byId("resGrid"), "lit-root") : null,
      gap: gapCard ? mount("litGap", gapCard, null, "lit-mount") : null,
      evidence: evidence ? mount("litEvidence", evidence, null, "lit-root") : null,
      refs: refs ? mount("litRefs", refs, null, "lit-mount") : null
    };
  }

  function message(text, cls) { var p = el("p", cls || "lit-sub", text); return p; }

  function paint(fn) { try { fn(); } catch (e) { if (W.console && console.error) console.error("literature-panels:", e); } }

  function rerender() {
    var d = STATE.payload, t = targets();
    if (!d) return;
    paint(function () {
      if (t.studies) { clear(t.studies); add(t.studies, renderCoverage(d), renderStudies(d)); }
      if (t.gap) {
        var old = q1("#research-gap ul");
        if (old) old.style.display = "none";
        clear(t.gap);
        t.gap.appendChild(hasGapAnalysis(d) ? renderGapSection(d) : renderFallbackGaps(STATE.chat));
      }
      if (t.evidence) { clear(t.evidence); t.evidence.appendChild(renderEvidenceAddon(d)); }
      if (t.refs) { clear(t.refs); t.refs.appendChild(renderRefsAddon(d)); }
    });
  }

  // fallback = true when the literature search gave nothing: the gap section then shows the gaps of the chat payload under the note.
  function showNote(text, fallback) {
    var t = targets();
    paint(function () {
      [t.studies, t.gap].forEach(function (n) {
        if (!n) return;
        clear(n);
        n.appendChild(message(text, "lit-withheld"));
      });
      if (fallback && t.gap) t.gap.appendChild(renderFallbackGaps(STATE.chat));
      var old = q1("#research-gap ul");
      if (old && t.gap) old.style.display = "none";
    });
  }

  /* ---------- polling ---------- */
  function stop() { if (STATE.timer) { clearTimeout(STATE.timer); STATE.timer = null; } }

  function poll(question, run, n) {
    if (run !== STATE.run) return;
    fetch(ENDPOINT, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ data: [question] }) })
      .then(function (res) {
        if (run !== STATE.run) return null;
        if (res.status === 503) { showNote("The literature search is not enabled on this deployment.", true); return null; }
        if (res.status === 429) {
          showNote("Many literature searches are running. Trying again in a moment.", true);
          STATE.timer = setTimeout(function () { poll(question, run, n); }, BUSY_MS);
          return null;
        }
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (data) {
        if (!data || run !== STATE.run) return;
        if (data.skipped) { showNote("Literature search is not run for this question.", true); return; }
        STATE.payload = data;
        rerender();
        if (data.pending && n < MAX_POLLS) STATE.timer = setTimeout(function () { poll(question, run, n + 1); }, POLL_MS);
        else if (data.pending) showNote("The search is still running after a long wait. The records retrieved so far are shown; gaps stay withheld.");
      })
      .catch(function () {
        if (run !== STATE.run) return;
        if (STATE.payload) return;   // keep what is already shown
        showNote("The literature search could not be reached. Please try again.", true);
      });
  }

  function start(question) {
    stop();
    STATE.run += 1;
    STATE.payload = null;
    STATE.question = question;
    STATE.shown = {};
    STATE.openCards = {};
    STATE.refsShown = PAGE;
    showNote("Searching PubMed, Europe PMC, OpenAlex and Crossref with expanded keywords. The first results appear within a few seconds; the rest update automatically.");
    poll(question, STATE.run, 0);
  }

  var base = typeof W.fillCards === "function" ? W.fillCards : function () {};
  W.fillCards = function (question, answer, payload) {
    try { base.apply(this, arguments); } catch (e) { if (W.console && console.error) console.error("literature-panels: base fillCards failed", e); }
    var d = payload && typeof payload === "object" ? payload : {};
    STATE.chat = d;
    var q = str(question).trim();
    // Research-backed responses: "retrieval_only" and "grounded_answer" (older proxies sent "research"). Not the clinical model mode.
    if (!q || ["retrieval_only", "grounded_answer", "research"].indexOf(d.mode) < 0 || (d.emergency && d.emergency.is_emergency)) return;
    paint(function () { start(q); });
  };
})();
