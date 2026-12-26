/* filters.js — year / study-type / classical-work filters for the live results.
 * Wraps window.fillCards: keeps the full payload, re-renders a filtered copy.
 */
(function () {
  "use strict";
  var D = document;
  var state = { year: "all", type: "all", work: "all" };
  var full = null, lastQ = "", lastA = "", base = null;

  function pretty(t) {
    if (t === "rct") return "Randomised trial";
    return String(t || "other").replace(/_/g, " ").replace(/\b\w/g, function (c) { return c.toUpperCase(); });
  }

  function select(label, opts, key) {
    var wrap = D.createElement("label");
    wrap.style.cssText = "display:flex;align-items:center;gap:6px;color:#475569;";
    var span = D.createElement("span");
    span.textContent = label;
    var s = D.createElement("select");
    s.style.cssText = "padding:4px 8px;border:1px solid #cbd5e1;border-radius:8px;font-size:13px;background:#fff;";
    opts.forEach(function (o) {
      var op = D.createElement("option");
      op.value = o.value;
      op.textContent = o.text;
      if (o.value === state[key]) op.selected = true;
      s.append(op);
    });
    s.addEventListener("change", function () { state[key] = s.value; render(); });
    wrap.append(span, s);
    return wrap;
  }

  function filtered() {
    var src = (full.sources || []).filter(function (s) {
      if (state.year !== "all" && !(Number(s.year) >= Number(state.year))) return false;
      if (state.type !== "all" && String(s.study_type || "other") !== state.type) return false;
      return true;
    });
    var keep = {};
    src.forEach(function (s) { keep[s.number] = true; });
    var find = (full.findings || []).filter(function (f) { return keep[f.source]; });
    var refs = (full.classical_refs || []).filter(function (r) {
      return state.work === "all" || String(r.work) === state.work;
    });
    var out = {};
    Object.keys(full).forEach(function (k) { out[k] = full[k]; });
    out.sources = src;
    out.findings = find;
    out.classical_refs = refs;
    return out;
  }

  function bar() {
    var el = D.getElementById("resultFilters");
    if (el) return el;
    var host = D.querySelector("#panel-integrated");
    if (!host || !host.parentNode) return null;
    el = D.createElement("div");
    el.id = "resultFilters";
    el.style.cssText = "display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:0 0 14px;padding:10px 14px;border:1px solid #e2e8f0;border-radius:12px;background:#ffffff;font-size:13px;";
    host.parentNode.insertBefore(el, host);
    return el;
  }

  function render() {
    if (!full || !base) return;
    var el = bar();
    if (!el) return;
    el.innerHTML = "";

    var years = {};
    (full.sources || []).forEach(function (s) { if (s.year) years[s.year] = true; });
    var yrs = Object.keys(years).sort().reverse();
    var yOpts = [{ value: "all", text: "All years" }];
    yrs.forEach(function (y) { yOpts.push({ value: y, text: "Since " + y }); });

    var types = {};
    (full.sources || []).forEach(function (s) { types[s.study_type || "other"] = true; });
    var tOpts = [{ value: "all", text: "All study types" }];
    Object.keys(types).sort().forEach(function (t) { tOpts.push({ value: t, text: pretty(t) }); });

    var works = {};
    (full.classical_refs || []).forEach(function (r) { works[r.work] = true; });
    var wOpts = [{ value: "all", text: "All works" }];
    Object.keys(works).sort().forEach(function (w) { wOpts.push({ value: w, text: w }); });

    el.append(select("Year", yOpts, "year"));
    el.append(select("Study type", tOpts, "type"));
    el.append(select("Classical work", wOpts, "work"));

    var data = filtered();
    var count = D.createElement("span");
    count.style.cssText = "color:#64748b;margin-left:auto;";
    count.textContent = "Showing " + data.sources.length + " of " + (full.sources || []).length +
      " studies \u00b7 " + data.classical_refs.length + " of " + (full.classical_refs || []).length + " passages" +
      (full.search_stats && full.search_stats.studies_off_topic ? " \u00b7 " + full.search_stats.studies_off_topic + (full.search_stats.studies_off_topic === 1 ? " study on another topic hidden" : " studies on other topics hidden") : "");
    el.append(count);

    var reset = D.createElement("button");
    reset.type = "button";
    reset.textContent = "Reset";
    reset.style.cssText = "padding:4px 10px;border:1px solid #cbd5e1;border-radius:8px;background:#f8fafc;cursor:pointer;font-size:13px;";
    reset.addEventListener("click", function () {
      state = { year: "all", type: "all", work: "all" };
      render();
    });
    el.append(reset);

    base(lastQ, lastA, data);
  }

  function install() {
    base = window.fillCards;
    if (typeof base !== "function") return;
    window.fillCards = function (question, answer, payload) {
      if (!payload) { base(question, answer, payload); return; }
      full = payload;
      lastQ = question;
      lastA = answer;
      state = { year: "all", type: "all", work: "all" };
      render();
    };
  }

  if (D.readyState === "loading") D.addEventListener("DOMContentLoaded", install);
  else install();
})();
