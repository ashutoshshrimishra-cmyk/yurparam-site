/* ANVESHA personal space v1: My Notes, Favourites and a small local behaviour engine.
   Everything stays in this browser (localStorage). Nothing is sent to any server. */
(function () {
  "use strict";
  var NS = "anv1.", HALF = 7 * 864e5, TTL = 6 * 36e5, CMAX = 12, CV = "c1d";
  var TOAST = /ready for backend integration|stored once a user account is connected/i;

  function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
  function T(id, label, q, area, keys, rel) {
    var parts = keys.map(function (k) { return /[a-z]/.test(k) ? "(?:^|[^a-z])" + esc(k) : esc(k); });
    return { id: id, label: label, q: q, area: area, rel: rel, re: new RegExp(parts.join("|")) };
  }
  /* Curated topic map (candidate list, needs expert review). Used only to suggest what to explore. */
  var LEX = [
    T("nidra", "Nidra (sleep)", "Nidra sleep Ayurveda research", "Sleep & Circadian Health", ["nidra", "sleep", "insomnia", "anidra", "circadian", "chronotype", "निद्रा", "नींद"], ["dinacharya", "manas", "ritucharya"]),
    T("dinacharya", "Dinacharya (daily routine)", "Dinacharya daily routine Ayurveda", "Lifestyle & Dinacharya", ["dinacharya", "dinacarya", "daily routine", "brahma muhurta", "दिनचर्या"], ["nidra", "ahara", "yoga"]),
    T("ritucharya", "Ritucharya (seasonal regimen)", "Ritucharya seasonal regimen Ayurveda", "Lifestyle & Dinacharya", ["ritucharya", "rtucarya", "seasonal", "ऋतुचर्या"], ["dinacharya", "agni", "panchakarma"]),
    T("panchakarma", "Panchakarma", "Panchakarma therapy benefits", "Preventive Health", ["panchakarma", "pancakarma", "vamana", "virechana", "basti", "पंचकर्म"], ["agni", "rasayana", "ritucharya"]),
    T("agni", "Agni (digestion, metabolism)", "Agni digestion metabolism Ayurveda", "Preventive Health", ["agni", "digestion", "digestive", "metabolism", "अग्नि"], ["ahara", "panchakarma", "dosha"]),
    T("ahara", "Ahara (diet)", "Ahara diet Ayurveda research", "Lifestyle & Dinacharya", ["ahara", "diet", "आहार"], ["agni", "dinacharya"]),
    T("rasayana", "Rasayana (rejuvenation)", "Rasayana rejuvenation Ayurveda", "Preventive Health", ["rasayana", "rejuvenat", "immunity", "रसायन"], ["panchakarma", "agni", "prakriti"]),
    T("prakriti", "Prakriti (constitution)", "Prakriti constitution Ayurveda", "Others", ["prakriti", "constitution", "प्रकृति"], ["dosha", "rasayana"]),
    T("dosha", "Dosha (Vata, Pitta, Kapha)", "Vata Pitta Kapha dosha research", "Others", ["dosha", "vata", "pitta", "kapha", "दोष"], ["prakriti", "agni"]),
    T("tvak", "Tvak (skin)", "Ayurveda skin health Kushtha research", "Skin Health", ["skin", "tvak", "twak", "kushtha", "kustha", "त्वचा"], ["ahara", "agni", "rasayana"]),
    T("manas", "Manas (mind, stress)", "Manas stress mental health Ayurveda", "Others", ["manas", "stress", "anxiety", "मानस", "तनाव"], ["nidra", "yoga"]),
    T("yoga", "Yoga and Pranayama", "Yoga pranayama Ayurveda research", "Lifestyle & Dinacharya", ["yoga", "pranayama", "योग", "प्राणायाम"], ["manas", "dinacharya", "nidra"]),
    T("shvasa", "Shvasa (breathing, asthma)", "Tamaka shvasa asthma Ayurveda", "Others", ["shvasa", "svasa", "asthma", "breathing", "respiratory", "श्वास", "दमा"], ["nidra", "ahara"])
  ];
  function lexById(id) { for (var i = 0; i < LEX.length; i++) if (LEX[i].id === id) return LEX[i]; return null; }

  /* ---------- storage ---------- */
  function load(k, d) { try { var v = localStorage.getItem(NS + k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
  function save(k, v) { try { localStorage.setItem(NS + k, JSON.stringify(v)); return true; } catch (e) { return false; } }
  function hash(s) { var x = 5381; for (var i = 0; i < s.length; i++) x = ((x << 5) + x + s.charCodeAt(i)) >>> 0; return x.toString(36); }
  function uid() { var p = load("profile", null); return p && p.id ? p.id : "guest"; }

  /* ---------- behaviour engine ---------- */
  function dec(x, now) { return (x.w || 0) * Math.pow(0.5, (now - (x.last || now)) / HALF); }
  function score(x, now) { return dec(x, now) + (x.pinned ? 5 : 0); }
  function meta(id, x) { var L = lexById(id); return L ? { label: L.label, q: L.q } : { label: (x && x.label) || id, q: (x && x.q) || (x && x.label) || id }; }
  function track(q) {
    var s = q.toLowerCase(), now = Date.now(), t = load(uid() + ".topics", {}), hit = false;
    LEX.forEach(function (L) {
      if (L.re.test(s)) { var x = t[L.id] || { w: 0, last: now }; x.w = dec(x, now) + 1; x.last = now; t[L.id] = x; hit = true; }
    });
    if (hit) save(uid() + ".topics", t);
  }
  function pin(id, label, q) {
    var t = load(uid() + ".topics", {}), x = t[id] || { w: 0, last: Date.now() };
    x.pinned = true; if (!lexById(id)) { x.label = label; x.q = q; }
    t[id] = x; save(uid() + ".topics", t);
  }
  function unpin(id) {
    var t = load(uid() + ".topics", {});
    if (t[id]) { t[id].pinned = false; if (!lexById(id)) delete t[id]; save(uid() + ".topics", t); }
  }
  function suggest(t, now) {
    var sc = {};
    Object.keys(t).forEach(function (id) {
      var L = lexById(id); if (!L) return;
      var s = score(t[id], now); if (s < 0.3) return;
      L.rel.forEach(function (r) { if (!(t[r] && t[r].pinned)) sc[r] = (sc[r] || 0) + s; });
    });
    var ids = Object.keys(sc).sort(function (a, b) { return sc[b] - sc[a]; }).slice(0, 5);
    var cold = !ids.length;
    if (cold) ids = ["dinacharya", "nidra", "panchakarma"].filter(function (r) { return !(t[r] && t[r].pinned); });
    return { ids: ids, cold: cold };
  }

  /* ---------- answer cache (same question within 6 h loads instantly) ---------- */
  function cget(key) { var e = load("cache." + CV, {})[key]; return e && Date.now() - e.ts < TTL ? e.t : null; }
  function cput(key, q, text) {
    if (text.length < 60 || text.length > 200000 || /did not finish in time/i.test(text)) return;
    // An answer with nothing found is asked again next time: the search may have been busy, or may have improved.
    try { var r = JSON.parse(text); if (r.research_status === "unavailable" || !((r.sources || []).length || (r.classical_refs || []).length)) return; } catch (e) { return; }
    var c = load("cache." + CV, {}); c[key] = { ts: Date.now(), q: q, t: text };
    Object.keys(c).sort(function (a, b) { return c[b].ts - c[a].ts; }).slice(CMAX).forEach(function (k) { delete c[k]; });
    if (!save("cache." + CV, c)) save("cache." + CV, {});
  }
  function recent() {
    var c = load("cache." + CV, {}), now = Date.now();
    return Object.keys(c).map(function (k) { return c[k]; }).filter(function (e) { return now - e.ts < TTL; })
      .sort(function (a, b) { return b.ts - a.ts; }).slice(0, 6);
  }
  var realFetch = window.fetch.bind(window);
  window.fetch = async function (input, init) {
    try {
      var url = typeof input === "string" ? input : (input && input.url) || "";
      if (/\/api\/chat(\?|$)/.test(url) && init && String(init.method || "").toUpperCase() === "POST" && typeof init.body === "string") {
        var d = JSON.parse(init.body), q = String((d.data && d.data[0]) || "").trim();
        if (q) {
          track(q);
          var key = q.toLowerCase().replace(/\s+/g, " ");
          var plain = !d.data[1] || !d.data[1].length;
          if (plain) {
            var hit = cget(key);
            if (hit) return new Response(hit, { status: 200, headers: { "Content-Type": "application/json", "X-Anvesha-Cache": "hit" } });
          }
          var res = await realFetch(input, init);
          if (plain && res.ok) { try { cput(key, q, await res.clone().text()); } catch (e) {} }
          return res;
        }
      }
    } catch (e) {}
    return realFetch(input, init);
  };

  /* ---------- helpers ---------- */
  function h(tag, props) {
    var e = document.createElement(tag); props = props || {};
    for (var k in props) {
      if (k === "class") e.className = props[k];
      else if (k === "text") e.textContent = props[k];
      else if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), props[k]);
      else e.setAttribute(k, props[k]);
    }
    for (var i = 2; i < arguments.length; i++) { var c = arguments[i]; if (c == null) continue; e.appendChild(typeof c === "string" ? document.createTextNode(c) : c); }
    return e;
  }
  function ago(ts) { var m = Math.round((Date.now() - ts) / 6e4); return m < 1 ? "just now" : m < 60 ? m + " min ago" : Math.round(m / 60) + " h ago"; }
  function normLink(v) {
    v = v.trim();
    if (/^10\.\d{4,9}\/\S+$/.test(v)) return "https://doi.org/" + v;
    if (/^\d{6,9}$/.test(v)) return "https://pubmed.ncbi.nlm.nih.gov/" + v + "/";
    if (!/^https?:\/\//i.test(v)) { if (/^[\w.-]+\.[a-z]{2,}(\/|$)/i.test(v)) v = "https://" + v; else return ""; }
    try { var u = new URL(v); return /^https?:$/.test(u.protocol) ? u.href : ""; } catch (e) { return ""; }
  }
  function host(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (e) { return u; } }

  function ask(q) {
    var els = [].slice.call(document.querySelectorAll("textarea,input[type=text],input[type=search],input:not([type])")).filter(function (e) {
      return !e.closest("#anv-panel,#signInOverlay") && !e.disabled && e.getClientRects().length > 0;
    });
    var box = els.filter(function (e) { return /ask|question|ayurveda|search/i.test(e.placeholder || ""); })[0] || els[0];
    closePanel();
    if (!box) return;
    var proto = box.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(box, q);
    box.dispatchEvent(new Event("input", { bubbles: true }));
    box.focus();
    var f = box.closest("form");
    if (f && f.requestSubmit) { f.requestSubmit(); return; }
    var btn = (f || box.parentElement || document).querySelector("button[type=submit],button");
    if (btn) btn.click();
    else box.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }));
  }

  /* ---------- panel ---------- */
  var P = {}, st = { view: "notes" };
  function chip(label, onMain, sym, aria, onSym) {
    var w = h("span", { class: "anv-cw" }, h("button", { type: "button", text: label, onclick: onMain }));
    if (sym) w.appendChild(h("button", { type: "button", text: sym, "aria-label": aria, onclick: onSym }));
    return w;
  }
  function build() {
    P.bd = h("div", { id: "anv-backdrop", onclick: closePanel });
    P.title = h("h2", { class: "anv-title" });
    P.who = h("div", { class: "anv-who" });
    P.body = h("div", { class: "anv-body" });
    P.panel = h("aside", { id: "anv-panel", role: "dialog", "aria-modal": "true" },
      h("header", { class: "anv-head" }, h("div", {}, P.title, P.who),
        h("button", { class: "anv-x", type: "button", "aria-label": "Close", text: "×", onclick: closePanel })),
      P.body);
    document.body.appendChild(P.bd); document.body.appendChild(P.panel);
  }
  function openPanel(view) { st.view = view; render(); P.bd.classList.add("anv-open"); P.panel.classList.add("anv-open"); }
  function closePanel() { if (P.panel) { P.bd.classList.remove("anv-open"); P.panel.classList.remove("anv-open"); } }
  function render() {
    var p = load("profile", null);
    P.title.textContent = st.view === "notes" ? "My Notes" : "Favourites";
    P.who.textContent = "";
    if (p) {
      P.who.appendChild(document.createTextNode("Mobile ••••" + p.tail + " · "));
      P.who.appendChild(h("button", { class: "anv-link", type: "button", text: "Change", onclick: function () { save("profile", null); render(); } }));
    }
    P.body.textContent = "";
    if (!p) { P.body.appendChild(regView()); return; }
    (st.view === "notes" ? notesView : favsView)(P.body);
  }
  function regView() {
    var inp = h("input", { class: "anv-in", type: "tel", inputmode: "numeric", maxlength: "13", placeholder: "10-digit mobile number", "aria-label": "Mobile number" });
    var err = h("p", { class: "anv-err" });
    function go() {
      var n = inp.value.replace(/\D/g, ""); if (n.length === 12 && n.slice(0, 2) === "91") n = n.slice(2);
      if (!/^[6-9]\d{9}$/.test(n)) { err.textContent = "Enter a valid 10-digit mobile number."; return; }
      var id = "u" + hash(n) + hash(n.split("").reverse().join("")), old = load("guest.topics", null);
      save("profile", { id: id, tail: n.slice(-4), at: Date.now() });
      if (old && !load(id + ".topics", null)) save(id + ".topics", old);
      render();
    }
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
    return h("section", { class: "anv-sec" }, h("h3", { text: "Create your space" }),
      h("p", { class: "anv-note", text: "Demo sign-in: no OTP is sent. Your notes and favourite topics stay in this browser only." }),
      h("div", { class: "anv-gap" }), inp, h("p", { class: "anv-note", text: "Enter 10 digits. The number must start with 6, 7, 8 or 9 (example: 9876543210)." }), err, h("button", { class: "anv-btn", type: "button", text: "Continue", onclick: go }));
  }
  function notesView(b) {
    var ti = h("input", { class: "anv-in", type: "text", maxlength: "200", placeholder: "Title (optional)" });
    var li = h("input", { class: "anv-in", type: "text", maxlength: "500", placeholder: "Paper link, DOI or PMID" });
    var ab = h("textarea", { class: "anv-in", rows: "5", maxlength: "4000", placeholder: "Paste the abstract or write a note" });
    var er = h("p", { class: "anv-err" });
    var sv = h("button", { class: "anv-btn", type: "button", text: "Save", onclick: function () {
      var url = "", raw = li.value.trim(), text = ab.value.trim();
      if (raw) { url = normLink(raw); if (!url) { er.textContent = "That does not look like a link, DOI or PMID."; return; } }
      if (!url && !text) { er.textContent = "Add a link or some text first."; return; }
      var list = load(uid() + ".notes", []);
      list.unshift({ id: Date.now().toString(36), kind: url && text ? "paper" : url ? "link" : "note", title: ti.value.trim() || (url ? host(url) : text.slice(0, 60)), url: url, text: text, ts: Date.now() });
      save(uid() + ".notes", list.slice(0, 100)); render();
    } });
    b.appendChild(h("section", { class: "anv-sec" }, h("h3", { text: "Add a paper, link or note" }), ti, li, ab, er, sv,
      h("p", { class: "anv-note", text: "Your own uploads stay in this browser. They are not verified and are not part of the retrieved evidence." })));
    var items = load(uid() + ".notes", []);
    var sec = h("section", { class: "anv-sec" }, h("h3", { text: "Saved (" + items.length + ")" }));
    if (!items.length) sec.appendChild(h("p", { class: "anv-note", text: "Nothing saved yet." }));
    items.forEach(function (it) {
      var row = h("article", { class: "anv-item" },
        h("div", { class: "anv-tag", text: it.kind === "paper" ? "Your paper · not verified" : it.kind === "link" ? "Saved link" : "Note" }),
        h("strong", { class: "anv-it", text: it.title }));
      if (it.url) row.appendChild(h("a", { class: "anv-a", href: it.url, target: "_blank", rel: "noopener noreferrer", text: it.url.replace(/^https?:\/\//, "").slice(0, 70) }));
      if (it.text) row.appendChild(h("details", {}, h("summary", { text: it.kind === "paper" ? "Abstract" : "Note" }), h("p", { text: it.text })));
      row.appendChild(h("button", { class: "anv-link", type: "button", text: "Delete", onclick: function () {
        save(uid() + ".notes", load(uid() + ".notes", []).filter(function (n) { return n.id !== it.id; })); render();
      } }));
      sec.appendChild(row);
    });
    b.appendChild(sec);
  }
  function addCustom(v) {
    v = v.trim(); if (!v) return;
    var s = v.toLowerCase(), L = null;
    for (var i = 0; i < LEX.length; i++) if (LEX[i].re.test(s)) { L = LEX[i]; break; }
    if (L) pin(L.id);
    else pin("c:" + (v.toLowerCase().replace(/[^a-z0-9\u0900-\u097f]+/g, "-").slice(0, 40) || hash(v)), v, v + " Ayurveda");
    render();
  }
  function favsView(b) {
    var now = Date.now(), t = load(uid() + ".topics", {});
    var pinned = Object.keys(t).filter(function (k) { return t[k].pinned; });
    var s1 = h("section", { class: "anv-sec" }, h("h3", { text: "Favourite topics" }));
    var row = h("div", { class: "anv-chips" });
    if (!pinned.length) s1.appendChild(h("p", { class: "anv-note", text: "Pick topics below. Tap one to ask about it." }));
    pinned.forEach(function (id) {
      var m = meta(id, t[id]);
      row.appendChild(chip(m.label, function () { ask(m.q); }, "×", "Remove from favourites", function () { unpin(id); render(); }));
    });
    s1.appendChild(row);
    s1.appendChild(h("h4", { text: "Add a topic" }));
    var add = h("div", { class: "anv-chips" });
    LEX.filter(function (L) { return !(t[L.id] && t[L.id].pinned); }).forEach(function (L) {
      add.appendChild(chip("+ " + L.label, function () { pin(L.id); render(); }));
    });
    var inp = h("input", { class: "anv-in", type: "text", maxlength: "60", placeholder: "Or type your own topic" });
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter") addCustom(inp.value); });
    s1.appendChild(add); s1.appendChild(inp);
    s1.appendChild(h("button", { class: "anv-btn anv-sm", type: "button", text: "Add", onclick: function () { addCustom(inp.value); } }));
    b.appendChild(s1);

    var freq = Object.keys(t).filter(function (k) { return !t[k].pinned && dec(t[k], now) >= 0.5; })
      .sort(function (a, c) { return dec(t[c], now) - dec(t[a], now); }).slice(0, 4);
    var s2 = h("section", { class: "anv-sec" }, h("h3", { text: "Frequently explored" }));
    if (!freq.length) s2.appendChild(h("p", { class: "anv-note", text: "Ask a few questions. The topics you explore most will appear here." }));
    var r2 = h("div", { class: "anv-chips" });
    freq.forEach(function (id) {
      var m = meta(id, t[id]);
      r2.appendChild(chip(m.label, function () { ask(m.q); }, "☆", "Add to favourites", function () { pin(id); render(); }));
    });
    s2.appendChild(r2); b.appendChild(s2);

    var sg = suggest(t, now);
    var s3 = h("section", { class: "anv-sec" }, h("h3", { text: sg.cold ? "Starting ideas" : "Suggested to explore" }));
    var r3 = h("div", { class: "anv-chips" });
    sg.ids.forEach(function (id) { var L = lexById(id); r3.appendChild(chip(L.label, function () { ask(L.q); }, "☆", "Add to favourites", function () { pin(id); render(); })); });
    s3.appendChild(r3);
    s3.appendChild(h("p", { class: "anv-note", text: "Topic ideas only, uncalibrated and not medical advice." }));
    b.appendChild(s3);

    var rc = recent();
    var s4 = h("section", { class: "anv-sec" }, h("h3", { text: "Recent questions (instant from cache)" }));
    if (!rc.length) s4.appendChild(h("p", { class: "anv-note", text: "Answers you retrieve are kept here for 6 hours." }));
    rc.forEach(function (e) {
      s4.appendChild(h("div", { class: "anv-row" }, h("button", { class: "anv-link", type: "button", text: e.q.slice(0, 70), onclick: function () { ask(e.q); } }), h("span", { text: ago(e.ts) })));
    });
    b.appendChild(s4);
  }

  /* ---------- wiring ---------- */
  function toastCheck(n) {
    var e = n && (n.nodeType === 3 ? n.parentElement : n);
    if (!e || e.nodeType !== 1 || e.closest("#anv-panel")) return;
    var tx = e.textContent || "";
    if (tx.length < 160 && TOAST.test(tx)) { e.style.display = "none"; e.setAttribute("data-anv-hid", "1"); }
    else if (e.getAttribute("data-anv-hid")) { e.style.display = ""; e.removeAttribute("data-anv-hid"); }
  }
  function init() {
    build();
    document.addEventListener("click", function (ev) {
      var n = ev.target;
      if (!n || !n.closest || n.closest("#anv-panel,#anv-backdrop")) return;
      for (var i = 0; i < 5 && n && n !== document.body; i++, n = n.parentElement) {
        var tx = (n.textContent || "").replace(/\s+/g, " ").trim().toLowerCase();
        if (tx === "my notes") { openPanel("notes"); return; }
        if (tx === "favourites" || tx === "favorites") { openPanel("favs"); return; }
      }
    }, true);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closePanel(); });
    new MutationObserver(function (ms) {
      ms.forEach(function (m) { toastCheck(m.target); m.addedNodes.forEach(toastCheck); });
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();

/* chat-attach: attach a PDF from the chat box, cycle prompts, stop while running */
(function () {
  "use strict";
  var armed = false, idx = 0;
  function $(id) { return document.getElementById(id); }
  function tpls() { return [].slice.call(document.querySelectorAll("#uploadTemplates button")); }
  function setVal(el, v) {
    var p = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(p, "value").set.call(el, v);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  }
  function grow(ta) { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 140) + "px"; }
  function composer() {
    var ta = $("drawerChatInput");
    return ta ? (ta.closest("form") || ta.parentElement) : null;
  }
  function apply(i) {
    var list = tpls(), ta = $("drawerChatInput"), pr = $("uploadPrompt");
    if (!list.length || !ta) return;
    idx = Math.max(0, Math.min(i, list.length - 1));
    list[idx].click();
    setTimeout(function () {
      if (pr) setVal(ta, pr.value);
      grow(ta); ta.scrollTop = 0;
      var s = $("anv-skip");
      if (s) {
        s.textContent = "Skip " + (idx + 1) + "/" + list.length;
        s.disabled = idx >= list.length - 1;
      }
    }, 140);
  }
  function show(on) {
    armed = on;
    var s = $("anv-skip"), ta = $("drawerChatInput"), host = composer();
    if (s) s.hidden = !on;
    if (host) host.classList.toggle("anv-armed", on);
    if (!on) {
      var f = $("uploadFile");
      if (f) { try { f.value = ""; } catch (e) {} }
      if (ta) { setVal(ta, ""); grow(ta); }
    }
  }
  function running(on) {
    var host = composer(), send = $("drawerSendButton");
    if (host) host.classList.toggle("anv-running", on);
    if (send) send.setAttribute("aria-label", on ? "Stop" : "Send question");
    clearTimeout(running.t); clearInterval(running.i);
    if (!on) return;
    running.t = setTimeout(function () { running(false); }, 120000);
    var r = $("uploadRun");
    if (r) running.i = setInterval(function () {
      if (!r.disabled) { clearInterval(running.i); running(false); }
    }, 700);
  }
  function stopNow() {
    running(false);
    var out = $("uploadOutput");
    if (out) out.classList.remove("anv-show-out");
  }
  function onFile() {
    var f = $("uploadFile");
    if (!f || !f.files || !f.files.length) return;
    show(true); apply(0);
  }
  function wire() {
    var nav = $("uploadOpen");
    if (nav) nav.style.display = "none";
    var ta = $("drawerChatInput");
    if (!ta) return;
    var host = composer();
    if (!host || !host.parentElement) return;

    var panel = $("uploadPanel");
    if (panel) {
      panel.hidden = false;
      panel.classList.add("anv-off");
      if (panel.parentElement !== document.body) document.body.appendChild(panel);
    }
    var sug = $("drawerSuggestions");
    if (sug) {
      var vis = [].slice.call(sug.querySelectorAll("button")).some(function (x) {
        return x.offsetParent !== null && !x.hidden;
      });
      sug.style.display = vis ? "" : "none";
    }
    var f = $("uploadFile");
    if (f && !f.dataset.anv) {
      f.dataset.anv = "1";
      f.addEventListener("change", function () { setTimeout(onFile, 300); });
    }
    if (!host.dataset.anvSub) {
      host.dataset.anvSub = "1";
      var fire = function (e) {
        if (!armed) return;
        e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
        var r = $("uploadRun"), t = $("drawerChatInput");
        window.__anvUserQ = t ? t.value.trim() : "";
        if (r) r.click();
        show(false); running(true);
      };
      host.addEventListener("submit", fire, true);
      host.addEventListener("click", function (e) {
        if (!armed || !e.target.closest) return;
        if (e.target.closest(".anv-send")) fire(e);
      }, true);
      host.addEventListener("keydown", function (e) {
        if (armed && e.key === "Enter" && !e.shiftKey) fire(e);
      }, true);
    }
    host.classList.add("anv-composer");
    if (!$("anv-skip")) {
      var sk = document.createElement("button");
      sk.type = "button"; sk.id = "anv-skip"; sk.textContent = "Skip";
      sk.hidden = true; sk.title = "Next prompt";
      sk.addEventListener("click", function () { apply(idx + 1); });
      host.appendChild(sk);
    }
    if (!armed) { var s2 = $("anv-skip"); if (s2) s2.hidden = true; }
    if ($("anv-clip")) return;

    var row = document.createElement("div");
    row.className = "anv-row";
    var clip = document.createElement("button");
    clip.id = "anv-clip"; clip.type = "button"; clip.title = "Attach a PDF";
    clip.setAttribute("aria-label", "Attach a PDF");
    clip.innerHTML = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5 12.6 19.9a5 5 0 0 1-7.1-7.1l8.5-8.5a3.5 3.5 0 0 1 4.9 5L10.3 17.8a2 2 0 0 1-2.8-2.8l7.8-7.8"/></svg>';
    clip.addEventListener("click", function () { var x = $("uploadFile"); if (x) x.click(); });
    row.appendChild(clip);
    var send = $("drawerSendButton") || host.querySelector("button[type=submit]");
    if (send && send !== clip) {
      send.classList.add("anv-send");
      send.removeAttribute("hidden");
      if (!send.dataset.anvStop) {
        send.dataset.anvStop = "1";
        send.addEventListener("click", function (ev) {
          if (!host.classList.contains("anv-running")) return;
          ev.preventDefault(); ev.stopPropagation(); ev.stopImmediatePropagation();
          stopNow();
        }, true);
      }
      row.appendChild(send);
    }
    host.appendChild(row);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
  var _anvObs = function () { if (document.body) new MutationObserver(wire).observe(document.body, { childList: true, subtree: true }); };
  if (document.body) _anvObs(); else document.addEventListener("DOMContentLoaded", _anvObs);
})();


/* Attach OCR context and separate IAST terms to the one PDF chat request. */
(function () {
  var realFetch = window.fetch;
  function wrap(ctx, q) {
    return "[[ANVESHA_PDF_CONTEXT]]\n" + ctx + "\n[[/ANVESHA_PDF_CONTEXT]]\n[[ANVESHA_USER_QUESTION]]\n" + q;
  }
  window.fetch = function (url, opts) {
    try {
      var u = typeof url === "string" ? url : ((url && url.url) || "");
      if (Array.isArray(window.__anvSearchTerms) && u.indexOf("/api/chat") !== -1 && opts && typeof opts.body === "string") {
        var b = JSON.parse(opts.body);
        if (Array.isArray(b.data) && typeof b.data[0] === "string" && b.data[0].indexOf("[[ANVESHA_PDF_CONTEXT]]") === 0) {
          b.pdf_search_terms = window.__anvSearchTerms;
          opts = Object.assign({}, opts, { body: JSON.stringify(b) });
        }
        window.__anvSearchTerms = null;
      }
    } catch (e) { window.__anvSearchTerms = null; }
    return realFetch.call(this, url, opts);
  };
  function toast(msg) {
    var e = document.getElementById("anvToast");
    if (!e) {
      e = document.createElement("div"); e.id = "anvToast";
      e.style.cssText = "position:fixed;right:16px;bottom:80px;z-index:99999;max-width:300px;background:#7a1f1f;color:#fff;padding:10px 14px;border-radius:12px;font:13px system-ui;box-shadow:0 4px 14px rgba(0,0,0,.25)";
      document.body.appendChild(e);
    }
    e.textContent = msg; e.style.display = "block";
    clearTimeout(toast.t); toast.t = setTimeout(function () { e.style.display = "none"; }, 7000);
  }
  document.addEventListener("anv-ocr", function (ev) {
    var d = ev.detail || {}, ta = document.getElementById("drawerChatInput");
    var q = window.__anvUserQ || ""; window.__anvUserQ = ""; if (q.length > 400 || /scanned PDF|Transcribe|OCR|Perform OCR/i.test(q)) q = "";
    if (!d.ok) { window.__anvCtx = null; window.__anvSearchTerms = null; toast(d.error || "The PDF could not be read."); return; }
    if (!String(d.text || "").trim()) { window.__anvCtx = null; window.__anvSearchTerms = null; toast("No text was found in this PDF."); return; }
    if (!ta) return;
    window.__anvCtx = d.text.replace(/\n*QUERIES:[\s\S]*$/i, "").trim().slice(0, 3000);
    window.__anvSearchTerms = Array.isArray(d.searchTerms) ? d.searchTerms.slice(0, 8) : [];
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(
      ta, q || "Summarise this PDF and explain the Ayurvedic terms in it.");
    ta.dispatchEvent(new Event("input", { bubbles: true }));
    var form = ta.closest("form"), send = document.getElementById("drawerSendButton");
    setTimeout(function () {
      if (form && form.requestSubmit) form.requestSubmit(); else if (send) send.click();
    }, 150);
  });
})();


/* PDF paath sirf us sawal ke saath jaata hai jo explore.js bhejta hai, ek hi baar */
window.__anvTake = function (q) {
  var c = window.__anvCtx;
  if (!c) return q;
  return "[[ANVESHA_PDF_CONTEXT]]\n" + c + "\n[[/ANVESHA_PDF_CONTEXT]]\n[[ANVESHA_USER_QUESTION]]\n" + q;
};


/* the attached PDF stays in memory until it is dropped, so follow-up questions use it */
(function () {
  "use strict";
  function chip() {
    var ta = document.getElementById("drawerChatInput");
    var host = ta && (ta.closest("form") || ta.parentElement);
    if (!host || !host.parentElement) return null;
    var c = document.getElementById("anv-pdfchip");
    if (!c) {
      c = document.createElement("div");
      c.id = "anv-pdfchip";
      c.innerHTML = '<span id="anv-pdfname"></span>';
      var x = document.createElement("button");
      x.type = "button"; x.textContent = "\u00d7"; x.title = "Forget this PDF";
      x.addEventListener("click", function () {
        window.__anvCtx = null; window.__anvSearchTerms = [];
        c.remove();
        var f = document.getElementById("uploadFile");
        if (f) { try { f.value = ""; } catch (e) {} }
      });
      c.appendChild(x);
      host.parentElement.insertBefore(c, host);
    }
    return c;
  }
  document.addEventListener("anv-ocr", function (ev) {
    var d = ev.detail || {};
    if (!d.ok) return;
    setTimeout(function () {
      if (!window.__anvCtx) return;
      var c = chip(); if (!c) return;
      var f = document.getElementById("uploadFile");
      var name = (f && f.files && f.files[0] && f.files[0].name) || "PDF";
      var n = document.getElementById("anv-pdfname");
      if (n) n.textContent = "\ud83d\udcc4 " + name + " \u00b7 attached";
    }, 400);
  });
})();


/* anv-chip-hide: the chip shows until the first question goes out, then it goes away */
(function () {
  "use strict";
  var orig = window.__anvTake;
  window.__anvTake = function (q) {
    var c = document.getElementById("anv-pdfchip");
    if (c) c.remove();
    return typeof orig === "function" ? orig(q) : q;
  };
})();
