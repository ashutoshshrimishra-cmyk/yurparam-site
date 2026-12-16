/* evidence-map.js
 * Topic evidence map. Reads one static file per topic, /assets/evidence_maps/<slug>.json (written by tools/build_evidence_map.py),
 * and shows
 *   - the topic, the total count and one count card per section (Classical references, Ayurveda research),
 *   - a knowledge map (SVG, no library): topic in the centre, one node per branch, and under each branch its two lanes,
 *   - the records behind any node (click a node),
 *   - "Level of evidence" bars from study_types, in the order given,
 *   - research gap candidates, candidate questions and insight sentences.
 *
 * Rules kept here:
 *   - every number on screen is read from the file. Nothing is summed. A share is shown only when the file's own total makes it
 *     checkable (the study types add up to counts.modern); otherwise the row has no share;
 *   - a branch has two counts, one per lane, and they are shown as two numbers. They are never added: one passage or paper can sit
 *     under several branches;
 *   - a lane with a count of 0 says "not found in the searched sources"; an empty list says so in words, with no placeholder figure;
 *   - the file lists record ids only (a PMID, a passage id or a reference string). Nothing else about a record is shown, so no
 *     abstract or passage text can appear, whatever lane the record is in;
 *   - a gap or question is a candidate, never a finding; thresholds are uncalibrated;
 *   - no wording that claims a treatment works is written by this file (tests/node/evidence_map.test.mjs checks);
 *   - all text goes in with textContent; links are https only.
 *
 * The shape of the file is read in ONE place, normalize(). If the generator changes, change only that function.
 * Pure functions are exported for tests/node/evidence_map.test.mjs.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.EvidenceMap = factory();
})(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  var BASE = "/assets/evidence_maps/";
  var INDEX_URL = BASE + "index.json";
  var SLUG = /^[a-z0-9][a-z0-9_-]{0,63}$/;
  var LANES = [
    { id: "classical", label: "Classical references", word: "classical" },
    { id: "modern", label: "Ayurveda research", word: "research" }
  ];
  var EMPTY = {
    records: "The map file lists no records for this node.",
    notFound: "Not found in the searched sources.",
    gaps: "No research gap was derived for this topic.",
    gapsNote: "This means the rules found none in the counted records. It does not mean there is none.",
    questions: "No candidate research question was derived for this topic.",
    insights: "No insight sentence is provided for this topic.",
    evidence: "No study types are given for this topic.",
    branches: "This map has no branches."
  };

  function EvidenceMapError(code, message) {
    var e = new Error(message || code);
    e.name = "EvidenceMapError";
    e.code = code;
    return e;
  }

  /* ---------- small helpers ---------- */
  function str(x, max) {
    if (x === null || x === undefined || typeof x === "object") return "";
    var s = String(x).trim();
    return max && s.length > max ? s.slice(0, max - 1).trimEnd() + "…" : s;
  }
  function arr(x) { return Array.isArray(x) ? x : []; }
  function isObj(x) { return x !== null && typeof x === "object" && !Array.isArray(x); }
  function count(x) { return typeof x === "number" && isFinite(x) && x >= 0 && Math.floor(x) === x ? x : null; }
  function pubmedUrl(pmid) { return /^\d{1,12}$/.test(str(pmid)) ? "https://pubmed.ncbi.nlm.nih.gov/" + str(pmid) + "/" : ""; }
  function candidateText(item, keys) {
    if (typeof item === "string") return str(item, 600);
    if (isObj(item)) for (var i = 0; i < keys.length; i++) if (str(item[keys[i]])) return str(item[keys[i]], 600);
    return "";
  }

  /* ---------- the contract: the only place that knows the file's field names ---------- */
  function normalize(raw) {
    if (!isObj(raw) || !Array.isArray(raw.branches)) {
      throw EvidenceMapError("not_a_map", "This file is not an evidence map.");
    }
    var counts = isObj(raw.counts) ? raw.counts : {};
    var model = {
      slug: str(raw.slug, 64),
      title: str(raw.topic || raw.title || raw.slug, 200) || "Untitled topic",
      terms: arr(raw.terms).map(function (t) { return str(t, 60); }).filter(Boolean).slice(0, 40),
      source: str(raw.source, 300),
      total: count(counts.total),
      sections: LANES.map(function (l) { return { id: l.id, label: l.label, count: count(counts[l.id]) }; }),
      branches: [], studyTypes: [], studyTypesTotal: null, gaps: [], questions: [], insights: []
    };
    arr(raw.branches).forEach(function (b, i) {
      if (!isObj(b)) return;
      var id = str(b.id, 60) || "b" + (i + 1);
      var records = isObj(b.records) ? b.records : {};
      model.branches.push({
        id: id, label: str(b.label, 200) || id,
        lanes: LANES.map(function (l) {
          var ids = arr(records[l.id]).filter(function (r) { return typeof r === "string" || typeof r === "number"; })
            .map(function (r) { return str(r, 80); }).filter(Boolean);
          return { id: id + ":" + l.id, lane: l.id, label: l.label, word: l.word, count: count(b[l.id]), ids: ids };
        })
      });
    });
    arr(raw.study_types).forEach(function (t) {
      if (isObj(t)) model.studyTypes.push({ label: str(t.label, 80) || "Not labelled", count: count(t.n) });
    });
    // A share is shown only if the file lets it be checked: the study types must add up to the file's own research count.
    var sum = 0, allCounted = model.studyTypes.length > 0;
    model.studyTypes.forEach(function (t) { if (t.count === null) allCounted = false; else sum += t.count; });
    var research = count(counts.modern);
    if (allCounted && research !== null && research > 0 && sum === research) model.studyTypesTotal = research;
    arr(raw.gaps).forEach(function (g) {
      var text = candidateText(g, ["statement", "text"]);
      if (text) model.gaps.push({ text: text });   // always shown as a candidate, whatever its kind says
    });
    arr(raw.questions).forEach(function (q) { var t = candidateText(q, ["text", "question"]); if (t) model.questions.push(t); });
    arr(raw.insights).forEach(function (q) { var t = candidateText(q, ["text", "sentence"]); if (t) model.insights.push(t); });
    return model;
  }

  // The topic list: { maps: [ { slug, topic } ] }
  function normalizeIndex(raw) {
    var out = [];
    arr(isObj(raw) ? raw.maps : null).forEach(function (m) {
      if (isObj(m) && SLUG.test(str(m.slug))) out.push({ slug: str(m.slug), topic: str(m.topic, 120) || str(m.slug) });
    });
    return out;
  }

  /* ---------- levels of evidence: order as given ---------- */
  function formatPercent(p) { return (Math.round(p * 10) / 10).toString().replace(/\.0$/, "") + "%"; }
  function evidenceRows(model) {
    var max = 0;
    model.studyTypes.forEach(function (t) { if (t.count !== null && t.count > max) max = t.count; });
    return model.studyTypes.map(function (t) {
      return {
        label: t.label, count: t.count,
        shareText: t.count !== null && model.studyTypesTotal ? formatPercent((t.count / model.studyTypesTotal) * 100) : "",
        bar: t.count !== null && max > 0 ? t.count / max : 0   // bar length only; relative to the largest group
      };
    });
  }

  // Count cards: the file's total, then one card per section.
  function countCards(model) {
    return { totals: model.total === null ? [] : [{ key: "total", label: "Records in this map", value: model.total }], sections: model.sections };
  }

  /* ---------- records behind a node ---------- */
  // A listed record is one string: a PMID, a passage id or a reference. Only that string is shown.
  function recordView(lane, value) {
    var v = str(value, 80);
    if (lane === "modern") {
      var url = pubmedUrl(v);
      return url ? { text: "PMID " + v, href: url, note: "" } : { text: v, href: "", note: "Record id. The map file gives no PMID for it." };
    }
    if (/^classical_[0-9a-f]+$/i.test(v)) return { text: v, href: "", note: "Passage id. The map file gives no reference or link for it." };
    return { text: v, href: "", note: "No link in the map file." };
  }

  function findNode(model, nodeId) {
    if (nodeId === "root") return { kind: "root", id: "root", label: model.title };
    for (var i = 0; i < model.branches.length; i++) {
      var b = model.branches[i];
      if (b.id === nodeId) return { kind: "branch", id: b.id, label: b.label, branch: b };
      for (var j = 0; j < b.lanes.length; j++) {
        if (b.lanes[j].id === nodeId) return { kind: "lane", id: nodeId, label: b.label + " – " + b.lanes[j].label, branch: b, lane: b.lanes[j] };
      }
    }
    return null;
  }

  function laneGroup(lane) {
    return {
      lane: lane.lane, heading: lane.label, count: lane.count, listed: lane.ids.length,
      notFound: lane.count === 0, records: lane.ids.map(function (id) { return recordView(lane.lane, id); })
    };
  }
  // Groups for a node: a branch lists both lanes, a lane node lists its own lane, the centre lists none.
  function nodeGroups(model, nodeId) {
    var n = findNode(model, nodeId);
    if (!n || n.kind === "root") return [];
    return n.kind === "branch" ? n.branch.lanes.map(laneGroup) : [laneGroup(n.lane)];
  }

  /* ---------- knowledge map layout (SVG user units; the SVG scales to its box) ---------- */
  function wrapLabel(label, maxChars, maxLines) {
    var words = str(label).split(/\s+/).filter(Boolean), lines = [], line = "";
    for (var i = 0; i < words.length; i++) {
      var next = line ? line + " " + words[i] : words[i];
      if (next.length <= maxChars || !line) line = next;
      else { lines.push(line); line = words[i]; }
    }
    if (line) lines.push(line);
    if (lines.length > maxLines) {
      lines = lines.slice(0, maxLines);
      lines[maxLines - 1] = lines[maxLines - 1].slice(0, Math.max(1, maxChars - 1)).trimEnd() + "…";
    }
    return lines.map(function (l) { return l.length > maxChars ? l.slice(0, maxChars - 1) + "…" : l; });
  }

  function countText(value) { return value === null ? "–" : String(value); }

  function layout(model) {
    var W = 1280, NODE_W = 200, BRANCH_H = 64, LANE_H = 52, ROW = 62, GAP = 14, PAD = 28;
    var CENTER = { w: 190, h: 82 }, BRANCH_DX = 300, LANE_DX = 535;
    var perSide = Math.ceil(model.branches.length / 2);
    var left = model.branches.slice(0, perSide), right = model.branches.slice(perSide);
    function place(list, side) {
      var y = PAD, nodes = [], dir = side === "left" ? -1 : 1;
      list.forEach(function (b) {
        var span = b.lanes.length * ROW, cy = y + span / 2;
        nodes.push({
          id: b.id, kind: "branch", side: side, label: b.label, x: W / 2 + dir * BRANCH_DX, y: cy, w: NODE_W, h: BRANCH_H,
          lines: wrapLabel(b.label, 22, 2),
          detail: b.lanes.map(function (l) { return countText(l.count) + " " + l.word; }).join(" · ")
        });
        b.lanes.forEach(function (l, j) {
          nodes.push({
            id: l.id, kind: "lane", lane: l.lane, parent: b.id, side: side, label: l.label, count: l.count,
            x: W / 2 + dir * LANE_DX, y: y + j * ROW + ROW / 2, w: NODE_W, h: LANE_H,
            lines: wrapLabel(l.label, 22, 2),
            detail: l.count === 0 ? "0 · not found" : countText(l.count)
          });
        });
        y += span + GAP;
      });
      return { nodes: nodes, height: list.length ? y - GAP + PAD : 2 * PAD };
    }
    var l = place(left, "left"), r = place(right, "right");
    var H = Math.max(l.height, r.height, 300);
    [l, r].forEach(function (side) {   // centre each side vertically in the canvas
      var dy = (H - side.height) / 2;
      side.nodes.forEach(function (n) { n.y += dy; });
    });
    var nodes = l.nodes.concat(r.nodes);
    var center = {
      id: "root", kind: "root", label: model.title, x: W / 2, y: H / 2, w: CENTER.w, h: CENTER.h, lines: wrapLabel(model.title, 18, 3),
      detail: model.total === null ? "" : model.total + " records"
    };
    var byId = {};
    nodes.forEach(function (n) { byId[n.id] = n; });
    var edges = nodes.map(function (n) {
      var from = n.kind === "lane" ? byId[n.parent] : center;
      var dir = n.side === "left" ? -1 : 1;
      var x1 = from.x + dir * from.w / 2, y1 = from.y, x2 = n.x - dir * n.w / 2, y2 = n.y, mx = (x1 + x2) / 2;
      return { from: from.id, to: n.id, d: "M" + x1 + "," + y1 + " C" + mx + "," + y1 + " " + mx + "," + y2 + " " + x2 + "," + y2 };
    });
    return { width: W, height: H, center: center, nodes: nodes, edges: edges };
  }

  function mapUrl(slug) { return SLUG.test(slug) ? BASE + encodeURIComponent(slug) + ".json" : ""; }

  var api = {
    BASE: BASE, INDEX_URL: INDEX_URL, SLUG: SLUG, LANES: LANES, EMPTY: EMPTY, normalize: normalize, normalizeIndex: normalizeIndex,
    layout: layout, recordView: recordView, evidenceRows: evidenceRows, countCards: countCards, nodeGroups: nodeGroups,
    findNode: findNode, wrapLabel: wrapLabel, mapUrl: mapUrl, EvidenceMapError: EvidenceMapError
  };
  if (typeof document === "undefined") return api;

  /* ---------- DOM ---------- */
  var D = document, W = window, SVGNS = "http://www.w3.org/2000/svg";
  var state = { model: null, selected: "root", topics: null };

  function el(tag, cls, text) {
    var n = D.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null && text !== "") n.textContent = String(text);
    return n;
  }
  function add(parent) {
    for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]);
    return parent;
  }
  function clear(n) { while (n && n.firstChild) n.removeChild(n.firstChild); }
  function link(href, text, cls) {
    var a = el("a", cls || "", text);
    a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer";
    return a;
  }
  function svg(tag, attrs) {
    var n = D.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  function $(id) { return D.getElementById(id); }
  function emptyLine(text) { return el("p", "tm-empty", text); }

  function renderCounts(model) {
    var box = $("tmCounts");
    clear(box);
    var head = el("div", "tm-head");
    add(head, el("h2", "tm-title", model.title));
    if (model.terms.length) add(head, el("p", "tm-meta", "Search terms used: " + model.terms.join(", ")));
    if (model.source) add(head, el("p", "tm-meta", "Source note in the file: " + model.source));
    add(box, head);
    var cards = el("div", "tm-cards"), shown = countCards(model);
    shown.totals.forEach(function (t) {
      add(cards, add(el("div", "tm-card tm-card--total"), el("span", "tm-card-num", t.value), el("span", "tm-card-label", t.label)));
    });
    shown.sections.forEach(function (s) {
      var card = el("div", "tm-card tm-card--" + (s.id === "classical" ? "left" : "right"));
      add(card, el("span", "tm-card-num", countText(s.count)), el("span", "tm-card-label", s.label));
      if (s.count === null) add(card, el("span", "tm-card-note", "No count in the file"));
      add(cards, card);
    });
    add(box, cards);
  }

  function renderMap(model) {
    var box = $("tmMap");
    clear(box);
    if (!model.branches.length) { add(box, emptyLine(EMPTY.branches)); return; }
    var L = layout(model);
    var s = svg("svg", { viewBox: "0 0 " + L.width + " " + L.height, role: "group", "aria-label": "Knowledge map of " + model.title, class: "tm-svg" });
    L.edges.forEach(function (e) { add(s, svg("path", { d: e.d, class: "tm-edge" })); });
    function nodeEl(n) {
      var cls = "tm-node tm-node--" + n.kind + (n.kind === "lane" ? " tm-node--" + (n.lane === "classical" ? "a" : "b") + (n.count === 0 ? " tm-node--zero" : "") : "");
      var spoken = n.label + (n.detail ? ", " + n.detail : "");
      var g = svg("g", { class: cls, tabindex: "0", role: "button", "data-node": n.id,
        transform: "translate(" + (n.x - n.w / 2) + "," + (n.y - n.h / 2) + ")", "aria-label": spoken });
      var title = svg("title", {});
      title.textContent = spoken;
      add(g, title);
      add(g, svg("rect", { width: n.w, height: n.h, rx: n.kind === "root" ? 18 : 12 }));
      var rows = n.lines.map(function (t) { return { text: t, cls: "tm-node-text" }; });
      if (n.detail) rows.push({ text: n.detail, cls: "tm-node-count" });
      var lh = 16, y0 = n.h / 2 - ((rows.length - 1) * lh) / 2 + 5;
      rows.forEach(function (row, i) {
        var t = svg("text", { x: 12, y: y0 + i * lh, class: row.cls });
        t.textContent = row.text;
        add(g, t);
      });
      function pick() { select(n.id); }
      g.addEventListener("click", pick);
      g.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
      return g;
    }
    add(s, nodeEl(L.center));
    L.nodes.forEach(function (n) { add(s, nodeEl(n)); });
    add(box, s);
  }

  function renderGroup(box, g) {
    add(box, el("h4", "tm-group", g.heading));
    var meta = [];
    if (g.count !== null) meta.push("Count in the map: " + g.count);
    meta.push("Listed in the file: " + g.listed + (g.count !== null ? " of " + g.count : ""));
    add(box, el("p", "tm-note", meta.join(" · ")));
    if (g.notFound) { add(box, emptyLine(EMPTY.notFound)); return; }
    if (!g.records.length) { add(box, emptyLine(EMPTY.records)); return; }
    var ul = el("ul", "tm-reclist");
    g.records.forEach(function (r) {
      var li = el("li", "tm-rec");
      add(li, r.href ? link(r.href, r.text, "tm-rec-title") : el("span", "tm-rec-title", r.text));
      if (r.note) add(li, el("div", "tm-rec-meta tm-nolink", r.note));
      add(ul, li);
    });
    add(box, ul);
  }

  function renderPanel() {
    var box = $("tmRecords");
    clear(box);
    var node = findNode(state.model, state.selected) || findNode(state.model, "root");
    add(box, add(el("header", "tm-panel-head"), el("h3", "", node.label)));
    if (node.kind === "root") {
      add(box, el("p", "tm-note", "The map file lists records for each branch and lane, not for the whole topic. Select a branch or one of its two lanes to see them."));
      return;
    }
    nodeGroups(state.model, node.id).forEach(function (g) { renderGroup(box, g); });
  }

  function select(id) {
    state.selected = id;
    Array.prototype.forEach.call(D.querySelectorAll("#tmMap .tm-node"), function (g) {
      g.classList.toggle("is-selected", g.getAttribute("data-node") === id);
    });
    renderPanel();
  }

  function renderEvidence(model) {
    var box = $("tmEvidence");
    clear(box);
    add(box, el("h3", "", "Level of evidence"));
    var rows = evidenceRows(model);
    if (!rows.length) { add(box, emptyLine(EMPTY.evidence)); return; }
    var ul = el("ul", "tm-bars");
    rows.forEach(function (r) {
      var li = el("li", "tm-bar");
      add(li, el("span", "tm-bar-label", r.label));
      var track = el("span", "tm-bar-track"), fill = el("span", "tm-bar-fill");
      fill.style.width = Math.round(r.bar * 100) + "%";
      add(track, fill);
      add(li, track);
      add(li, el("span", "tm-bar-count", countText(r.count)));
      add(li, el("span", "tm-bar-share", r.shareText));
      add(ul, li);
    });
    add(box, ul);
    add(box, el("p", "tm-note", model.studyTypesTotal
      ? "Bars are drawn relative to the largest group. Shares are of the " + model.studyTypesTotal + " research records counted in the map. Order as given in the map file."
      : "Bars are drawn relative to the largest group. No share is shown because the map file gives no total that these counts add up to. Order as given in the map file."));
  }

  function renderCandidates(model) {
    var gaps = $("tmGaps"), qs = $("tmQuestions"), ins = $("tmInsights");
    clear(gaps); clear(qs); clear(ins);
    add(gaps, el("h3", "", "Research gap candidates"));
    add(gaps, el("p", "tm-note", "Candidates derived by rules from the counted records. They are not findings and not expert confirmed. Any threshold behind them is uncalibrated."));
    if (!model.gaps.length) { add(gaps, emptyLine(EMPTY.gaps)); add(gaps, el("p", "tm-note", EMPTY.gapsNote)); }
    else {
      var gl = el("ul", "tm-list");
      model.gaps.forEach(function (g) { add(gl, add(el("li", ""), el("span", "tm-tag", "Candidate"), el("span", "", " " + g.text))); });
      add(gaps, gl);
    }
    add(qs, el("h3", "", "Candidate research questions"));
    add(qs, el("p", "tm-note", "Questions to examine, not findings."));
    if (!model.questions.length) add(qs, emptyLine(EMPTY.questions));
    else {
      var ql = el("ul", "tm-list");
      model.questions.forEach(function (q) { add(ql, add(el("li", ""), el("span", "tm-tag", "Candidate"), el("span", "", " " + q))); });
      add(qs, ql);
    }
    add(ins, el("h3", "", "Insights"));
    if (!model.insights.length) add(ins, emptyLine(EMPTY.insights));
    else model.insights.forEach(function (t) { add(ins, el("p", "tm-insight", t)); });
  }

  function show(model) {
    state.model = model;
    state.selected = "root";
    $("tmBody").hidden = false;
    renderCounts(model);
    renderMap(model);
    renderEvidence(model);
    renderCandidates(model);
    select("root");
  }

  function status(text, isError) {
    var s = $("tmStatus");
    s.textContent = text;
    s.className = "tm-status" + (isError ? " is-error" : "");
    s.hidden = !text;
  }

  function fetchJson(url, missing) {
    return fetch(url, { headers: { Accept: "application/json" } }).then(function (res) {
      var type = res.headers.get("content-type") || "";
      if (!res.ok || type.indexOf("json") < 0) throw EvidenceMapError("not_found", missing);
      return res.json().catch(function () { throw EvidenceMapError("invalid_json", "The map file is not valid JSON."); });
    });
  }

  function load(slug) {
    var url = mapUrl(slug);
    $("tmBody").hidden = true;
    if (!url) { status("Choose a topic from the list.", false); return Promise.resolve(); }
    status("Loading…", false);
    return fetchJson(url, "No map file named “" + slug + "” was found.")
      .then(function (raw) { show(normalize(raw)); status("", false); })
      .catch(function (e) { status(e && e.name === "EvidenceMapError" ? e.message : "The map could not be loaded.", true); });
  }

  function fillTopics(topics, wanted) {
    var select_ = $("tmSlug");
    clear(select_);
    var seen = {};
    var placeholder = el("option", "", "Choose a topic");
    placeholder.value = "";
    add(select_, placeholder);
    topics.forEach(function (t) { var o = el("option", "", t.topic); o.value = t.slug; seen[t.slug] = true; add(select_, o); });
    if (wanted && SLUG.test(wanted) && !seen[wanted]) { var extra = el("option", "", wanted); extra.value = wanted; add(select_, extra); }
    select_.value = wanted && SLUG.test(wanted) ? wanted : "";
  }

  function loadTopics(wanted) {
    if (state.topics) return Promise.resolve();
    return fetchJson(INDEX_URL, "The topic list was not found.")
      .then(function (raw) { state.topics = normalizeIndex(raw); fillTopics(state.topics, wanted); })
      .catch(function () {
        state.topics = null;   // try again the next time the tab is opened
        fillTopics([], wanted);
        if (!wanted) status("The topic list could not be loaded.", true);
      });
  }

  function init() {
    var pick = $("tmSlug");
    if (!pick) return;
    pick.addEventListener("change", function () {
      var slug = pick.value;
      load(slug);
      try { var u = new URL(W.location.href); if (slug) u.searchParams.set("map", slug); else u.searchParams.delete("map"); W.history.replaceState(null, "", u); } catch (e) { /* keep the page usable */ }
    });
    var wanted = "";
    try { wanted = (new URL(W.location.href).searchParams.get("map") || "").toLowerCase(); } catch (e) { wanted = ""; }
    var tab = $("tab-topicmap");
    if (wanted) {
      if (tab) tab.click();
      loadTopics(wanted).then(function () { return load(wanted); });
    } else if (tab) {
      tab.addEventListener("click", function () { loadTopics(""); });   // the topic list is fetched when the tab is first opened
    }
  }
  if (D.readyState === "loading") D.addEventListener("DOMContentLoaded", init);
  else init();
  return api;
});
