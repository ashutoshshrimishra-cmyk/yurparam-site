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
  // "Not medical advice" alone did not say the thing that matters: the sentence check rejected this text, so the
  // verses and studies on the page may not support it.
  var UNCHECKED_NOTE = "(General explanation. It could not be checked against the sources shown here, which may not "
    + "support what it says. Not medical advice.)";
  var MAX_REFS = 5, MAX_FINDINGS = 5, MAX_STUDIES = 8, MAX_GAPS = 3, MAX_LIMITS = 4;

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
  var NO_STUDY_LINE = "No modern study on this exact topic was found yet.";
  // What each check looked at, in plain words. Each line restates the rule it stands for and adds no claim of its own;
  // the rule's own sentence is shown beside it. No rule code, category or file name is ever shown to the reader.
  var RULE_CHECK = {
    "CO-1": "The idea from the classical verses was looked for in the studies that were found. None of them names it.",
    "CO-2": "A classical verse was looked for that defines what the studies talk about. None was found.",
    "POP-1": "Who each study was done on was looked for. None of them says.",
    "POP-2": "Who each study was done on was looked at. Every study that says so used animals or cells, not people.",
    "INT-1": "What was given or tested was looked for in each study. None of them says.",
    "INT-2": "What was given or tested was looked for. Only one study says, so there is nothing to compare it with.",
    "OUT-1": "What each study measured was looked for. None of them says.",
    "OUT-2": "What was measured was looked at. Only laboratory readings, nothing a patient would notice.",
    "MET-1": "The kind of each study was checked. None is a randomised trial, systematic review or meta-analysis.",
    "MET-2": "How much of each study could be read was checked. Only the summaries were available, not the full papers.",
    "MET-3": "A comparison group was looked for in each study. None of them says it had one.",
    "MET-4": "How many people took part was looked at. Every study that says so had only a small number.",
    "CON-1": "What the studies concluded was compared. Some report an effect and some report no difference."
  };
  var GAP_WORDS = [
    [/randomi[sz]ed|controlled trial|meta-analysis|systematic review/i, "No strong study, such as a randomised trial, has tested this yet.", "studies"],
    [/^no classical (passage|verse)/i, "No classical verse was found that explains this idea.", "classical"],
    [/intervention|exposure/i, "The studies found do not clearly say what was given or tested.", "studies"],
    [/outcome/i, "The studies found do not clearly report their results.", "studies"],
    [/no modern study|research gap/i, NO_STUDY_LINE],
    [/human/i, "Most of what was found was not tested in people.", "studies"]
  ];
  // Limits of this page: what the search could not do, or found and is not allowed to show yet. They are not gaps in
  // research, so they never join the gap lines -- but they were being dropped instead of moved, and the reader was
  // left unaware that verses had matched and were being held for a licence check, or that the search had not
  // finished. Each entry turns one backend sentence into plain words; {n} is read back out of that sentence.
  var LIMIT_WORDS = [
    [/not cleared for public display|licence review pending/i,
      "{n} classical verse(s) matched your question but cannot be shown yet, because their licence is still being checked."],
    [/retrieval steps did not finish|results may be incomplete/i,
      "The search did not finish in time, so something may be missing from this page."],
    [/none covered the question well enough to display|did not match the question closely enough to display/i,
      "Records were found, but none matched your question closely enough to show here."],
    [/have no verifiable verse number/i,
      "{n} classical passage(s) matched but have no verse number that can be checked, so they are not quoted."],
    [/not enough evidence to answer it/i,
      "No source that was found covers the question well enough to answer it."],
    [/cover only part of the question/i,
      "The sources that were found are related, but cover only part of your question."],
    // api/topic.mjs writes this when a retrieved study is about something else. NOT_A_GAP matched both "matched a
    // word of the question" and "not shown", so the reader was never told that studies had been found and set aside.
    [/matched a word of the question but (were|was) about another topic/i,
      "{n} study(ies) matched a word of your question but were about another topic, so they are not shown."]
  ];
  function isLimit(text) {
    for (var i = 0; i < LIMIT_WORDS.length; i++) if (LIMIT_WORDS[i][0].test(text)) return true;
    return false;
  }
  // Plain limit lines, from the backend's own sentences and from the counts the payload carries. Nothing is inferred:
  // a limit is listed only when the payload says it happened.
  function pageLimits(d) {
    var out = [];
    arr(d.gaps).forEach(function (raw) {
      var text = str(raw).trim();
      if (!text) return;
      for (var i = 0; i < LIMIT_WORDS.length; i++) {
        if (!LIMIT_WORDS[i][0].test(text)) continue;
        var leading = /^(\d+)\b/.exec(text);
        out.push(LIMIT_WORDS[i][1].replace("{n}", leading ? leading[1] : "Some"));
        return;
      }
    });
    var held = d.withheld_records;
    if (held && typeof held === "object" && count0(held.count)) {
      out.push(count0(held.count) + " study(ies) that matched can be listed only by title and journal for now, "
        + "while their licence is being checked.");
    }
    return dedupe(out).slice(0, MAX_LIMITS);
  }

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

  // Each row keeps the checks it came from, so the card can show the reader how the line was reached. The plain text
  // is unchanged: several checks can map onto one sentence, and then that row carries all of them.
  function gapRows(d) {
    var hasStudies = retrievedCount(d, "sources") > 0, hasVerses = retrievedCount(d, "classical_refs") > 0;
    if (!hasStudies && !hasVerses) return [];
    var whole = W.__lastResearch || {};
    var hasStrong = arr(d.sources).concat(arr(whole.sources)).some(function (s) {
      return s && (/^(rct|meta_analysis|systematic_review)$/.test(str(s.study_type)) || /randomi[sz]ed|meta-analys|systematic review/i.test(str(s.title)));
    });
    var raw = arr(d.gaps).map(function (g) { return { text: str(g), rule: null }; })
      .concat(arr(d.gap_candidates).map(function (c) { return { text: str(c && c.statement), rule: c || null }; }));
    var out = [];
    function keep(text, rule) { out.push({ text: text, rules: rule ? [rule] : [] }); }
    raw.forEach(function (item) {
      var g = str(item.text).trim();
      if (!g) return;
      for (var i = 0; i < GAP_WORDS.length; i++) {
        if (GAP_WORDS[i][0].test(g)) {
          var about = GAP_WORDS[i][2];
          if (about === "classical" && hasVerses) return;
          if (about === "studies" && !hasStudies) return;
          // Never "no randomised trial" above a list that holds one.
          if (i === 0 && hasStrong) return;
          keep(GAP_WORDS[i][1], item.rule);
          return;
        }
      }
      if (/classical/i.test(g) && hasVerses && /^no |not (found|retrieved)/i.test(g)) return;
      if (isLimit(g)) return;   // a limit of the search; pageLimits() says it in plain words instead
      if (!NOT_A_GAP.test(g) && g.length <= 160) keep(noCites(g), item.rule);
    });
    if (!hasStudies) out.unshift({ text: NO_STUDY_LINE, rules: [] });
    var merged = [];   // same as dedupe(): the first wording wins, and the later row's checks join it
    out.forEach(function (row) {
      for (var j = 0; j < merged.length; j++) {
        if (sameIdea(merged[j].text, row.text)) { merged[j].rules = merged[j].rules.concat(row.rules); return; }
      }
      merged.push({ text: row.text, rules: row.rules.slice() });
    });
    return merged.slice(0, MAX_GAPS);
  }

  function plainGaps(d) { return gapRows(d).map(function (row) { return row.text; }); }

  /* ---------- how a gap line was reached ---------- */
  function count0(v) { return typeof v === "number" && isFinite(v) && v > 0 ? v : 0; }
  function day(value) { var m = /^(\d{4}-\d{2}-\d{2})/.exec(str(value)); return m ? m[1] : ""; }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  // The chain is built only from what the payload actually carries. A step with no data is left out rather than
  // filled in: nothing here is inferred, and no number is written that did not come from the search.
  function gapChain(d, row) {
    var log = d.search_log && typeof d.search_log === "object" ? d.search_log : {};
    var stats = d.search_stats && typeof d.search_stats === "object" ? d.search_stats : {};
    var steps = [];

    var searched = [];
    arr(log.queries).forEach(function (q) {
      if (!q || !str(q.text).trim()) return;
      searched.push((q.variant === "expanded" ? "Related words were added: " : "Your question was searched as: ") + str(q.text).trim());
    });
    arr(log.databases).forEach(function (db) {
      if (!db || !str(db.name).trim()) return;
      var made = day(db.index_built_at);
      searched.push("Searched in " + str(db.name).trim() + (made ? ", in a copy of it made on " + made : ""));
    });
    if (searched.length) steps.push({ heading: "What was searched", lines: searched });

    var c = log.counts && typeof log.counts === "object" ? log.counts : {};
    var found = [];
    if (count0(c.screened)) found.push(plural(count0(c.screened), "record was", "records were") + " read and checked against your question.");
    if (count0(c.included) || count0(c.excluded)) {
      found.push(count0(c.included) + " were kept and " + count0(c.excluded) + " were set aside as being about something else.");
    }
    if (count0(stats.studies_off_topic)) {
      found.push(plural(count0(stats.studies_off_topic), "further study was", "further studies were") + " left out of this page as being on another topic.");
    }
    if (count0(stats.passages_found)) found.push(plural(count0(stats.passages_found), "classical passage was", "classical passages were") + " found.");
    if (found.length) steps.push({ heading: "How many were found", lines: found });

    var byNumber = {};
    arr(d.sources).forEach(function (item) { if (item && item.number !== null && item.number !== undefined) byNumber[String(item.number)] = item; });
    var refs = arr(d.classical_refs), ids = [], seen = {};
    row.rules.forEach(function (rule) {
      arr(rule && rule.evidence_ids).forEach(function (id) { var key = str(id); if (key && !seen[key]) { seen[key] = true; ids.push(key); } });
    });
    var used = [], elsewhere = 0;
    ids.forEach(function (id) {
      var asStudy = /^S(\d+)$/.exec(id);
      if (asStudy) {
        var item = byNumber[asStudy[1]];
        if (!item) { elsewhere += 1; return; }
        var title = plainTitle(item.title) || "A study without a title";
        used.push(item.year ? title + " (" + item.year + ")" : title);
        arr(d.findings).forEach(function (f) {
          if (f && f.source === item.number && str(f.text).trim()) used.push("It states: " + noCites(f.text));
        });
        return;
      }
      var asVerse = /^C(\d+)$/.exec(id);
      if (asVerse) {
        var ref = refs[Number(asVerse[1]) - 1];
        if (!ref) { elsewhere += 1; return; }
        used.push([str(ref.work).trim(), str(ref.reference).trim()].filter(Boolean).join(" ") || "A classical passage");
        return;
      }
      elsewhere += 1;
    });
    if (elsewhere) {
      used.push(plural(elsewhere, "record counted here is", "records counted here are") + " not listed on this page.");
    }
    if (used.length) steps.push({ heading: "What was counted as evidence", lines: used });

    var reached = [];
    row.rules.forEach(function (rule) {
      var gist = RULE_CHECK[str(rule && rule.rule_id)];
      if (gist) reached.push(gist);
      var sentence = noCites(str(rule && rule.statement));
      if (sentence) reached.push("Written in full: " + sentence);
      var basis = str(rule && rule.basis_note).trim();
      if (basis) reached.push("This was worked out " + basis + ".");
    });
    if (!row.rules.length) reached.push("This line comes from the search itself, not from a check over the studies.");
    reached.push("It is a candidate, not a settled finding: no expert has reviewed it, and the limits it was judged against are not calibrated.");
    steps.push({ heading: "How this line was reached", lines: reached });

    return steps;
  }

  /* ---------- the two cards ---------- */
  function renderAyurveda(question, d) {
    setText("ayuTitle", str(question).trim() || "Your question");
    setText("ayuSummary", plainAnswer(d));

    var box = byId("references");
    if (box) {
      Array.prototype.slice.call(box.children).forEach(function (n) { if (n.tagName !== "H3") box.removeChild(n); });
      var refs = arr(d.classical_refs).filter(function (r) { return r && (str(r.text).trim() || r.chapter); }).slice(0, MAX_REFS);
      if (!refs.length) box.appendChild(el("p", "plain-empty", NOT_FOUND));
      refs.forEach(function (r) {
        var bq = el(r.chapter ? "p" : "blockquote", r.chapter ? null : "plain-verse", str(r.chapter ? r.gist : r.text).trim());
        if (!r.chapter) bq.setAttribute("lang", "sa");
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

  // Folded away, so the card still reads as a few plain lines; open it and every step is there to follow.
  function chainBlock(d, row) {
    var details = el("details", "gap-chain");
    details.appendChild(el("summary", null, "How this was worked out"));
    gapChain(d, row).forEach(function (step, index) {
      details.appendChild(el("h4", null, (index + 1) + ". " + step.heading));
      var list = el("ul");
      step.lines.forEach(function (line) { list.appendChild(el("li", null, line)); });
      details.appendChild(list);
    });
    return details;
  }

  function renderGaps(d) {
    var card = byId("research-gap");
    if (!card) return;
    var rows = gapRows(d), limits = pageLimits(d);
    card.hidden = !rows.length && !limits.length;
    var lit = byId("litGap");
    if (lit) lit.parentNode.removeChild(lit);   // the long literature-search block is not part of this view
    var ul = card.querySelector("ul");
    if (!ul) { ul = el("ul"); card.appendChild(ul); }
    ul.style.display = "";
    clear(ul);
    rows.forEach(function (row) {
      var li = el("li", null, row.text);
      li.appendChild(chainBlock(d, row));
      ul.appendChild(li);
    });
    ul.hidden = !rows.length;
    var old = byId("gap-limits");
    if (old) old.parentNode.removeChild(old);
    if (!limits.length) return;
    // Kept apart from the gap lines on purpose: these say what this page could not show, which is not the same thing
    // as something research has not studied.
    var block = el("div", "gap-limits");
    block.id = "gap-limits";
    block.appendChild(el("h4", null, "What this page could not show"));
    var list = el("ul");
    limits.forEach(function (line) { list.appendChild(el("li", null, line)); });
    block.appendChild(list);
    card.appendChild(block);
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
  W.__plainLayout = { plainAnswer: plainAnswer, plainGaps: plainGaps, gapRows: gapRows, gapChain: gapChain, pageLimits: pageLimits, findings: findings };
})();
