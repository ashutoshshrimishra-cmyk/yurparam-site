/* live-panels.js
 * Fills every tab of the Explorer from the live research payload (through window.fillCards).
 * No topic text lives here: each sentence comes from the payload, or is a fixed status message.
 */
(function () {
  "use strict";
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
  var W = window, D = document;
  var NOTE = "font-size:12px;color:#64748b;margin-top:8px;line-height:1.45;overflow-wrap:anywhere;";
  var ASK = "Ask a question to begin";
  var WAIT = "Appears after you ask a question";
  var NO_CLASSICAL = "No classical verse was found for this question.";
  var NO_MODERN = "No modern study was retrieved for this question.";
  var NO_GAP = "No research gap was derived for this question.";
  var NO_GAP_NOTE = "This means the rules found none in the retrieved records. It was not found in the searched sources; that does not mean no research exists.";
  var NO_EVIDENCE_MAP = "No evidence map was derived for this question. No classical passage or modern record was found in the searched sources.";
  var NO_FINDING = "No reported result sentence was found in the retrieved sources.";
  var NO_DATA = "No research data was returned for this question. The research service may be starting up; please try again.";
  var TIER = {
    strong: "Evidence found in the retrieved records",
    evidence_found: "Evidence found in the retrieved records",
    weak: "Only related evidence was found",
    related_evidence_only: "Only related evidence was found",
    none: "Insufficient evidence in the searched sources",
    insufficient_evidence: "Insufficient evidence in the searched sources"
  };

  /* ---------- small helpers ---------- */
  function byId(id) { return D.getElementById(id); }
  function q1(sel, root) { return (root || D).querySelector(sel); }
  function arr(x) { return Array.isArray(x) ? x : []; }
  function str(x) { return x === null || x === undefined ? "" : String(x); }
  function setText(id, v) { var n = byId(id); if (n) n.textContent = str(v); }
  function clear(n) { while (n && n.firstChild) n.removeChild(n.firstChild); }
  function drop(n) { if (n && n.parentNode) n.parentNode.removeChild(n); }
  function shorten(t, max) {
    t = str(t).trim();
    return t.length > max ? t.slice(0, max - 1).replace(/\s+$/, "") + "\u2026" : t;
  }
  function uniq(list) {
    var seen = {}, out = [];
    list.forEach(function (x) { var k = str(x); if (k && !seen[k]) { seen[k] = true; out.push(k); } });
    return out;
  }
  function pretty(s) {
    var t = str(s).replace(/[_-]+/g, " ").trim();
    return t ? t.charAt(0).toUpperCase() + t.slice(1) : "";
  }
  function joinList(x) { return Array.isArray(x) ? x.map(str).filter(Boolean).join(", ") : str(x); }
  function firstSentence(t) {
    t = str(t).trim();
    var m = t.match(/^[\s\S]*?[.?!\u0964](?=\s|$)/);
    return m ? m[0] : t;
  }
  function el(tag, cls, text) {
    var n = D.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = str(text);
    return n;
  }
  function safeUrl(u) { var t = str(u).trim(); return /^https?:\/\//i.test(t) ? t : ""; }
  function anchor(href, label) {
    var url = safeUrl(href);
    if (!url) return null;
    var a = el("a", null, label);
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.style.cssText = "display:inline-block;margin:6px 12px 0 0;font-size:12px;color:#2563eb;";
    return a;
  }
  function recordLinks(r) {
    var out = [], pmid = str(r.pmid).replace(/\D/g, ""), doi = str(r.doi).trim();
    if (safeUrl(r.url)) out.push(anchor(r.url, "Open source"));
    if (pmid) out.push(anchor("https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/", "PMID " + pmid));
    if (/^10\.\d{4,9}\/\S+$/.test(doi)) out.push(anchor("https://doi.org/" + encodeURI(doi), "DOI"));
    return out.filter(Boolean);
  }
  function tierText(meta) { var t = meta && meta.evidence_tier; if (t && typeof t === "object") t = t.state || t.overall; return TIER[str(t).toLowerCase()] || ""; }
  function worksOf(refs) { return uniq(refs.map(function (r) { return r.work; })); }
  function countBy(list) {
    var c = {};
    list.forEach(function (x) { var k = str(x) || "unspecified"; c[k] = (c[k] || 0) + 1; });
    return Object.keys(c).map(function (k) { return c[k] + " " + pretty(k).toLowerCase(); }).join(", ");
  }
  function withheldCount(d) {
    var w = d.withheld_records;
    return w && typeof w === "object" ? (Number(w.count) || arr(w.records).length) : 0;
  }
  function headTag(root, fallback) {
    var h = root && root.querySelector("h1,h2,h3,h4,h5");
    return h ? h.tagName.toLowerCase() : fallback;
  }
  function note(text) { var p = el("p", "live-note", text); p.style.cssText = NOTE; return p; }
  function card(tag, title, text, noteText) {
    var a = el("article");
    a.appendChild(el(tag || "h3", null, title));
    if (text) a.appendChild(el("p", null, text));
    if (noteText) a.appendChild(note(noteText));
    return a;
  }
  function tagOf(g) { return (g && g.getAttribute("data-h")) || "h3"; }
  function dropPlaceholders(n) {
    if (!n) return;
    Array.prototype.slice.call(n.querySelectorAll(".live-placeholder")).forEach(drop);
  }

  /* ---------- list helpers (clone the existing <li> look) ---------- */
  function setLiText(li, text) {
    var spans = li.querySelectorAll("span"), strong = li.querySelector("strong");
    if (strong && spans.length) { strong.textContent = "\u2014"; spans[spans.length - 1].textContent = text; }
    else if (spans.length) { spans[spans.length - 1].textContent = text; }
    else { li.textContent = text; }
  }
  function remember(list) {
    if (!list || list.__liTpl) return;
    var f = list.firstElementChild, c = f ? f.cloneNode(true) : null;
    if (c) { c.classList.remove("live-placeholder"); if (!c.getAttribute("class")) c.removeAttribute("class"); }
    list.__liTpl = c;
  }
  function newLi(list, text) {
    var li = list && list.__liTpl ? list.__liTpl.cloneNode(true) : el("li");
    setLiText(li, text);
    return li;
  }
  function resetList(list, text) {
    if (!list) return;
    remember(list);
    clear(list);
    var li = newLi(list, text);
    li.classList.add("live-placeholder");
    list.appendChild(li);
  }
  function ensureList(list, text) {
    if (!list) return;
    dropPlaceholders(list);
    if (!list.children.length) list.appendChild(newLi(list, text));
  }
  function retitle(h, text) {
    var nodes = h.childNodes, i;
    for (i = nodes.length - 1; i >= 0; i--) {
      if (nodes[i].nodeType === 3 && nodes[i].nodeValue.trim()) { nodes[i].nodeValue = " " + text; return; }
    }
    var s = h.querySelector("span");
    if (s && !s.children.length) { s.textContent = text; return; }
    h.appendChild(D.createTextNode(" " + text));
  }

  /* ---------- one-time reset: remove every pre-written sample ---------- */
  function initIntegrated() {
    setText("ayuTitle", ASK);
    setText("ayuSummary", "Classical passages and modern studies are retrieved live for your question. Nothing here is pre-written.");
    var refs = byId("references");
    if (refs) {
      Array.prototype.slice.call(refs.querySelectorAll("blockquote, cite")).forEach(drop);
      dropPlaceholders(refs);
      var p = el("p", "live-placeholder", "Classical passages appear here after you ask a question.");
      p.style.cssText = "font-size:13px;color:#475569;margin:0;";
      refs.appendChild(p);
    }
    var dots = q1("#ayurveda-view .dot-list");
    resetList(dots, WAIT + ".");
    var blk = dots && dots.parentNode, hh = blk && blk.querySelector("h2,h3,h4");
    if (hh && /rationale/i.test(hh.textContent)) retitle(hh, "Classical sources used");
    var rs = q1("#research-view .summary-copy");
    if (rs) {
      var h = rs.querySelector("h1,h2,h3"), p2 = rs.querySelector("p");
      if (h) h.textContent = "Modern research appears here";
      if (p2) p2.textContent = "No study has been retrieved yet. Ask a question below.";
    }
    drop(q1(".card-heading--research small"));
    resetList(q1("#research-view .check-list"), "Findings appear after you ask a question.");
    resetList(q1("#research-view .study-list"), "Studies appear after you ask a question.");
    setText("takeawayText", "Ask a question to see an integrated takeaway built from the retrieved sources.");
    resetList(q1("#research-gap ul"), "Gap candidates appear after you ask a question.");
    Array.prototype.forEach.call(D.querySelectorAll("footer p"), function (f) {
      if (/illustrative/i.test(f.textContent)) {
        f.textContent = "Educational prototype. Results are retrieved live and shown with their sources. Not medical advice.";
      }
    });
  }
  function prepareHero(panel, titleId, leadId, leadText) {
    var hero = panel && q1(".focused-hero, [class*='hero']", panel);
    if (!hero) return;
    var h = hero.querySelector("h1,h2,h3"), p = hero.querySelector("p");
    if (h) { h.id = titleId; h.textContent = ASK; }
    if (p) { p.id = leadId; p.textContent = leadText; }
  }
  function prepareGrid(panel, gridId) {
    if (!panel) return;
    var hero = q1(".focused-hero, [class*='hero']", panel), first = q1("article", panel), g = null;
    if (first && first.parentNode !== panel && !(hero && first.parentNode.contains(hero))) {
      g = first.parentNode;
    } else {
      Array.prototype.slice.call(panel.querySelectorAll("article")).forEach(drop);
      g = el("div", "focused-grid");
      panel.appendChild(g);
    }
    g.id = gridId;
    g.setAttribute("data-h", headTag(first, "h3"));
    clear(g);
    g.appendChild(card(tagOf(g), "Nothing retrieved yet", "Ask a question in the search bar below."));
  }
  function prepareEvidence(panel) {
    if (!panel) return;
    var nodes = panel.querySelectorAll(".map-node"), i, k;
    for (i = 0; i < nodes.length && i < 3; i++) {
      var texty = [], all = nodes[i].querySelectorAll("*");
      for (k = 0; k < all.length; k++) {
        if (!all[k].children.length && all[k].textContent.trim() && !/^(svg|use|path|g|title|desc)$/i.test(all[k].tagName)) texty.push(all[k]);
      }
      if (texty.length >= 2) { var t = texty[texty.length - 1]; t.id = "evSmall" + (i + 1); t.textContent = WAIT; }
    }
    if (!byId("evGrid")) {
      var map = q1(".map-panel", panel), g = el("div", (byId("ayuGrid") || {}).className || "focused-grid");
      g.id = "evGrid";
      g.setAttribute("data-h", tagOf(byId("ayuGrid")));
      if (map && map.parentNode) map.parentNode.insertBefore(g, map.nextSibling); else panel.appendChild(g);
    }
  }
  function prepareTakeaways(panel) {
    var list = panel && q1(".takeaway-list", panel);
    if (!list) return;
    list.id = "tkList";
    list.setAttribute("data-h", headTag(list.querySelector("article"), "h2"));
    clear(list);
    list.appendChild(takeawayItem(list, 1, "Nothing retrieved yet", "Takeaways are built only from the retrieved sources, after you ask a question."));
  }
  function takeawayItem(list, n, title, text) {
    var art = el("article"), box = el("div");
    art.appendChild(el("span", null, "0" + n));
    box.appendChild(el(tagOf(list), null, title));
    box.appendChild(el("p", null, text));
    art.appendChild(box);
    return art;
  }
  function badge(text, colour) { return el("span", "reference-type reference-type--" + colour, text); }
  function prepareReferences(panel) {
    var box = panel && q1(".reference-panel", panel);
    if (!box) return;
    var sample = null;
    Array.prototype.slice.call(box.children).forEach(function (c) {
      if (c.classList.contains("reference-paper-card")) return;
      if (!sample) sample = c;
      drop(c);
    });
    box.setAttribute("data-h", headTag(sample, "h2"));
    var a = el("article");
    a.appendChild(badge("Live", "blue"));
    a.appendChild(el(tagOf(box), null, "References appear here"));
    a.appendChild(el("p", null, "Ask a question to list the classical passages and modern records that were used."));
    a.className = "live-placeholder";
    box.appendChild(a);
  }
  function init() {
    if (W.__livePanelsReady) return;
    W.__livePanelsReady = true;
    var ay = byId("panel-ayurveda"), rs = byId("panel-research");
    [
      initIntegrated,
      function () { prepareHero(ay, "ayuPanelTitle", "ayuPanelLead", "Classical passages are retrieved live and shown with their reference and licence. Only passages cleared for public display appear."); },
      function () { prepareGrid(ay, "ayuGrid"); },
      function () { prepareHero(rs, "resTitle", "resLead", "Modern studies are retrieved live from the searched sources. Nothing here is pre-written."); },
      function () { prepareGrid(rs, "resGrid"); },
      function () { prepareEvidence(byId("panel-evidence")); },
      function () { prepareTakeaways(byId("panel-takeaways")); },
      function () { prepareReferences(byId("panel-references")); }
    ].forEach(function (step) {
      try { step(); } catch (e) { log("init step failed", e); }
    });
  }

  /* ---------- renderers (question, payload) ---------- */
  function renderNoData(q) {
    setText("ayuPanelTitle", q);
    setText("ayuPanelLead", NO_DATA);
    setText("resTitle", q);
    setText("resLead", NO_DATA);
    ["ayuGrid", "resGrid", "evGrid"].forEach(function (id) {
      var g = byId(id);
      if (g) { clear(g); g.appendChild(card(tagOf(g), "No data", NO_DATA)); }
    });
    ["evSmall1", "evSmall2", "evSmall3"].forEach(function (id) { setText(id, "No data"); });
    var tk = byId("tkList");
    if (tk) { clear(tk); tk.appendChild(takeawayItem(tk, 1, "No data", NO_DATA)); }
    var rp = q1("#panel-references .reference-panel");
    if (rp) {
      dropPlaceholders(rp);
      var a = el("article");
      a.appendChild(badge("Live", "blue"));
      a.appendChild(el(tagOf(rp), null, "No references"));
      a.appendChild(el("p", null, NO_DATA));
      rp.appendChild(a);
    }
  }

  function renderAyurveda(q, d) {
    var refs = arr(d.classical_refs).filter(Boolean);
    var held = Number(d.meta && d.meta.classical_withheld_by_licence) || 0;
    setText("ayuPanelTitle", q);
    var lead = refs.length
      ? plural(refs.length, "classical reference", "classical references") + " from " + plural(worksOf(refs).length, "work", "works") + ", each shown with its reference and licence."
      : NO_CLASSICAL;
    if (held > 0) lead += " " + plural(held, "more verse is", "more verses are") + " not shown yet.";
    setText("ayuPanelLead", lead);
    var g = byId("ayuGrid");
    if (!g) return;
    clear(g);
    refs.slice(0, 12).forEach(function (r) {
      g.appendChild(card(tagOf(g),
        [r.work, r.reference].filter(Boolean).join(" \u00b7 ") || "Classical passage",
        shorten(r.text || r.gist, 700),
        r.licence ? "Licence: " + r.licence : ""));
    });
    if (!refs.length) g.appendChild(card(tagOf(g), "Nothing to show", held > 0 ? "Passages were found but are withheld pending licence review." : "No classical passage was found for this question. Try the Sanskrit term, for example nidra for sleep."));
  }

  /* Grounded answer: the fixed label comes first, then only the sentences that were checked against their sources. */
  function leadText(d) {
    if (W.__plainLayout && typeof W.__plainLayout.plainAnswer === "function") return W.__plainLayout.plainAnswer(d);
    var a = str(d.answer).trim();
    if ((d.model_status === "not_working" || d.model_status === "unchecked") && a.indexOf("\n\n") >= 0) a = a.slice(a.indexOf("\n\n") + 2);
    return a;
  }

  function renderResearch(q, d) {
    var sources = arr(d.sources).filter(Boolean), held = withheldCount(d), tt = tierText(d.meta);
    setText("resTitle", q);
    setText("resLead", leadText(d) || NO_MODERN);
    var g = byId("resGrid");
    if (!g) return;
    clear(g);
    var h = tagOf(g);
    g.appendChild(card(h, "Evidence strength",
      (tt ? tt + ". " : "") + sources.length + " record(s) displayed" + (held ? " and " + held + " not displayed (licence review)." : "."),
      tt ? "Tier thresholds are not yet calibrated against expert review." : ""));
    sources.slice(0, 12).forEach(function (s) {
      var a = card(h, str(s.title) || ("Source " + str(s.number)),
        [s.journal, s.year, s.study_type].filter(Boolean).join(" \u00b7 "),
        s.abstract_only ? "Abstract-only record." : "");
      recordLinks(s).forEach(function (l) { a.appendChild(l); });
      g.appendChild(a);
    });
    var w = d.withheld_records;
    if (w && arr(w.records).length) {
      var box = card(h, str(w.label) || (held + " records not displayed (licence review)"));
      var ul = el("ul");
      ul.style.cssText = "margin:8px 0 0;padding-left:18px;font-size:13px;";
      w.records.slice(0, 15).forEach(function (r) {
        if (!r) return;
        var li = el("li");
        li.style.marginBottom = "6px";
        li.appendChild(D.createTextNode([r.title, [r.journal, r.year].filter(Boolean).join(", ")].filter(Boolean).join(" \u00b7 ") + " "));
        recordLinks(r).forEach(function (l) { li.appendChild(l); });
        ul.appendChild(li);
      });
      box.appendChild(ul);
      g.appendChild(box);
    }
  }

  // Evidence map lists. Reference, title, journal, year, study type and links only: never abstract or passage text.
  function evidenceStudies(d) {
    var sources = arr(d.sources).filter(Boolean);
    var matrix = d.evidence_matrix && Array.isArray(d.evidence_matrix.studies) ? d.evidence_matrix.studies.filter(Boolean) : [];
    var designByPmid = {};
    matrix.forEach(function (m) { if (m.pmid && m.design) designByPmid[str(m.pmid)] = str(m.design); });
    var rows = sources.map(function (s) {
      return { title: str(s.title) || "Source " + str(s.number), journal: str(s.journal), year: s.year, design: designByPmid[str(s.pmid)] || str(s.study_type), links: recordLinks(s) };
    });
    if (!rows.length) {   // matrix rows without a source row: design and PMID only
      matrix.forEach(function (m) {
        rows.push({ title: "Study " + str(m.evidence_id), journal: "", year: "", design: str(m.design), links: recordLinks({ pmid: m.pmid }) });
      });
    }
    return rows;
  }
  function listCard(h, title, items, noteText) {
    var box = card(h, title);
    var ul = el("ul");
    ul.style.cssText = "margin:8px 0 0;padding-left:18px;font-size:13px;";
    items.forEach(function (it) {
      var li = el("li");
      li.style.marginBottom = "6px";
      li.appendChild(D.createTextNode(it.text + " "));
      it.links.forEach(function (l) { li.appendChild(l); });
      ul.appendChild(li);
    });
    box.appendChild(ul);
    if (noteText) box.appendChild(note(noteText));
    return box;
  }

  function renderEvidence(q, d) {
    var refs = arr(d.classical_refs).filter(Boolean), sources = arr(d.sources).filter(Boolean);
    var matrix = d.evidence_matrix && Array.isArray(d.evidence_matrix.studies) ? d.evidence_matrix.studies.filter(Boolean) : [];
    var bridges = arr(d.concept_bridges).filter(Boolean), tt = tierText(d.meta);
    setText("evSmall1", refs.length ? plural(refs.length, "verse", "verses") + " \u00b7 " + shorten(worksOf(refs).join(", "), 90) : (withheldCount(d) ? "Found, but not cleared for public display" : "No passage found"));
    setText("evSmall2", (tt || "Evidence strength not reported") + " \u00b7 " + bridges.length + " approved concept bridge(s)");
    var designs = matrix.length
      ? countBy(matrix.map(function (s) { return s.design || s.study_design || s.study_type; }))
      : countBy(sources.map(function (s) { return s.study_type; }));
    setText("evSmall3", sources.length + " record(s)" + (sources.length ? " \u00b7 " + designs : ""));
    var g = byId("evGrid");
    if (!g) return;
    clear(g);
    var h = tagOf(g);
    var studies = evidenceStudies(d), held = withheldCount(d);
    if (!refs.length && !studies.length && !held && !arr(d.gap_candidates).filter(Boolean).length) g.appendChild(card(h, "Evidence map", NO_EVIDENCE_MAP));
    if (refs.length) {
      g.appendChild(listCard(h, "Classical passages (" + refs.length + ")", refs.slice(0, 12).map(function (r) {
        return { text: [r.work, r.reference].filter(Boolean).join(" \u00b7 ") || "Classical passage", links: safeUrl(r.url) ? [anchor(r.url, "Open source")].filter(Boolean) : [] };
      }), "Reference and link only. The passage text is on the Ayurveda View." + (refs.length > 12 ? " Showing 12 of " + refs.length + "." : "")));
    }
    if (studies.length) {
      g.appendChild(listCard(h, "Modern studies (" + studies.length + ")", studies.slice(0, 12).map(function (s) {
        var meta = [s.journal, s.year, s.design ? pretty(s.design) : ""].filter(Boolean).join(" \u00b7 ");
        return { text: s.title + (meta ? " \u2014 " + meta : ""), links: s.links };
      }), "Title, journal, year, study type and links only." + (studies.length > 12 ? " Showing 12 of " + studies.length + "." : "")));
    }
    if (held) g.appendChild(card(h, held + " record(s) not displayed", "", "Licence review: the records are held back and their text is never shown here."));
    // Research gaps in plain, deduplicated words (plain-layout.js), not one card per rule.
    var plainGaps = W.__plainLayout && typeof W.__plainLayout.plainGaps === "function" ? W.__plainLayout.plainGaps(d) : [];
    if (plainGaps.length) g.appendChild(listCard(h, "Research gaps", plainGaps.map(function (t) { return { text: t, links: [] }; }), ""));
    if (bridges.length) {
      var lines = bridges.slice(0, 6).map(function (b) {
        var a = str(b.term || b.classical_term || b.source), t = str(b.target_term || b.modern_term || b.target), rel = str(b.relation || b.label);
        var c = b.confidence && typeof b.confidence === "object" && ["high", "medium", "low"].indexOf(b.confidence.band) >= 0 ? b.confidence.band : "";
        return a && t ? a + " \u2192 " + t + (rel ? " (" + rel + ")" : "") + (c ? ", evidence support " + c : "") : "";
      }).filter(Boolean);
      g.appendChild(card(h, "Approved concept bridges", lines.join("; ") || bridges.length + " reviewer-approved mapping(s)",
        "Only mappings approved by an expert reviewer are shown. Evidence support counts how much of the evidence shown mentions both terms; it is a fixed rule, not a check that the mapping is correct."));
    }
    var log = d.search_log;
    if (log && typeof log === "object") {
      var parts = Object.keys(log).slice(0, 8).map(function (k) {
        var v = log[k];
        if (typeof v === "number" || typeof v === "string") return pretty(k) + ": " + shorten(v, 60);
        return Array.isArray(v) ? pretty(k) + ": " + v.length : "";
      }).filter(Boolean);
      if (parts.length) g.appendChild(card(h, "Search log (summary)", parts.join(" \u00b7 ")));
    }
  }

  function renderTakeaways(q, d) {
    var list = byId("tkList");
    if (!list) return;
    clear(list);
    var sources = arr(d.sources).filter(Boolean), findings = arr(d.findings).filter(Boolean), refs = arr(d.classical_refs).filter(Boolean);
    var cands = arr(d.gap_candidates).filter(Boolean), tt = tierText(d.meta), first = findings[0];
    var gap = cands.length ? str(cands[0].statement) : str(arr(d.gaps)[0]);
    [
      ["Evidence strength", (tt ? tt + ". " : "") + sources.length + " record(s) displayed."],
      ["What the sources report", first ? "\u201c" + shorten(first.text, 260) + "\u201d" + (first.source ? " [source " + first.source + "]" : "") : NO_FINDING],
      ["Classical grounding", refs.length ? plural(refs.length, "classical verse", "classical verses") + " from " + shorten(worksOf(refs).join(", "), 120) + "." : NO_CLASSICAL],
      ["Research gap candidate", gap ? gap + " (candidate \u2014 needs expert review)" : NO_GAP]
    ].forEach(function (it, i) { list.appendChild(takeawayItem(list, i + 1, it[0], it[1])); });
  }

  function renderReferences(q, d) {
    var box = q1("#panel-references .reference-panel");
    if (!box) return;
    Array.prototype.slice.call(box.children).forEach(function (c) {
      if (!c.classList.contains("reference-paper-card")) drop(c);
    });
    var h = tagOf(box), refs = arr(d.classical_refs).filter(Boolean), sources = arr(d.sources).filter(Boolean);
    refs.forEach(function (r) {
      var a = el("article");
      a.appendChild(badge("Classical", "green"));
      a.appendChild(el(h, null, str(r.work) || "Classical work"));
      a.appendChild(el("p", null, [r.reference, r.licence].filter(Boolean).join(" \u00b7 ")));
      if (r.attribution) a.appendChild(note(shorten(str(r.attribution).replace(/\s*\([^()]*@[^()]*\)/g, "").replace(/\S+@\S+/g, ""), 240)));
      box.appendChild(a);
    });
    sources.forEach(function (s) {
      var a = el("article");
      a.appendChild(badge("Research", "blue"));
      a.appendChild(el(h, null, str(s.title) || ("Source " + str(s.number))));
      a.appendChild(el("p", null, [s.journal, s.year].filter(Boolean).join(" \u00b7 ")));
      recordLinks(s).forEach(function (l) { a.appendChild(l); });
      box.appendChild(a);
    });
    if (!refs.length && !sources.length) {
      var e = el("article");
      e.appendChild(badge("Live", "blue"));
      e.appendChild(el(h, null, "No references for this question"));
      e.appendChild(el("p", null, "No classical passage or modern record could be listed publicly."));
      box.appendChild(e);
    }
  }

  /* Integrated Answer tab: top up whatever cards-live.js has not filled */
  function finishIntegrated(q, d, has) {
    var refs = arr(d.classical_refs).filter(Boolean), held = withheldCount(d), a = str(d.answer).trim();
    var box = byId("references");
    if (box) {
      dropPlaceholders(box);
      if (!box.querySelector("blockquote")) {
        if (refs.length) {
          refs.slice(0, 3).forEach(function (r) {
            box.appendChild(el("blockquote", null, shorten(r.text, 400)));
            box.appendChild(el("cite", null, "\u2014 " + [r.work, r.reference].filter(Boolean).join(", ")));
          });
        } else if (!box.querySelector("p")) {
          var n = el("p", "live-note", has ? NO_CLASSICAL : NO_DATA);
          n.style.cssText = "font-size:13px;color:#475569;margin:0;";
          box.appendChild(n);
        }
      }
    }
    ensureList(q1("#ayurveda-view .dot-list"), has ? NO_CLASSICAL : NO_DATA);
    ensureList(q1("#research-view .check-list"), has ? NO_FINDING : NO_DATA);
    var studies = q1("#research-view .study-list");
    ensureList(studies, has ? NO_MODERN : NO_DATA);
    if (studies && held) {
      var li = newLi(studies, "");
      var st = li.querySelector("strong"), sp = li.querySelectorAll("span");
      if (st && sp.length) { st.textContent = "Not displayed (licence review)"; sp[sp.length - 1].textContent = held + " record(s) \u2014 listed under Modern Research View."; }
      else li.textContent = "Not displayed (licence review): " + held + " record(s) \u2014 listed under Modern Research View.";
      studies.appendChild(li);
    }
    var lead = q1("#research-view .summary-copy p");
    if (lead) lead.textContent = leadText(d) || (has ? NO_MODERN : NO_DATA);
    setText("takeawayText", a ? firstSentence(a)
      : (has ? "No summary sentence was generated for this question; see the passages and records listed." : NO_DATA));
    var gl = q1("#research-gap ul");
    if (gl) {
      remember(gl);
      var texts = arr(d.gaps).map(str).filter(Boolean).concat(
        arr(d.gap_candidates).map(function (c) { return c ? str(c.statement) : ""; }).filter(Boolean).map(function (t) { return t + " (candidate)"; }));
      clear(gl);
      (texts.length ? texts : [has ? NO_GAP + " " + NO_GAP_NOTE : NO_DATA]).slice(0, 6).forEach(function (t) { gl.appendChild(newLi(gl, t)); });
    }
  }

  /* ---------- wire-up ---------- */
  function log(what, e) { if (W.console && console.error) console.error("live-panels: " + what, e); }
  if (byId("panel-integrated") || D.readyState !== "loading") init();
  else D.addEventListener("DOMContentLoaded", init);

  var base = typeof W.fillCards === "function" ? W.fillCards : function () {};
  W.fillCards = function (question, answer, payload) {
    try { base.apply(this, arguments); } catch (e) { log("base fillCards failed", e); }
    var d = payload && typeof payload === "object" ? payload : {};
    if (d.mode === "model" && typeof d.answer === "string" && d.answer.trim()) d = Object.assign({}, d, { answer: "General background, not checked against sources. Not medical advice. " + d.answer });
    var has = Array.isArray(d.sources) || Array.isArray(d.classical_refs) || !!d.meta;
    var q = str(question);
    init();
    (has ? [renderAyurveda, renderResearch, renderEvidence, renderTakeaways, renderReferences] : [renderNoData]).concat([finishIntegrated])
      .forEach(function (fn) {
        try { fn(q, d, has); } catch (e) { log(fn.name, e); }
      });
  };
})();
