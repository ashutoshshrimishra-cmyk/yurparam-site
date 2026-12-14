(function () {
  if (document.getElementById("liveFixStyle")) return;
  const s = document.createElement("style");
  s.id = "liveFixStyle";
  s.textContent = [
    ".perspective-card,.card-body,.summary-copy,.summary-row,.detail-block,.detail-grid,.takeaway-card,.research-gap-card{height:auto;min-height:0;max-height:none;overflow:visible;}",
    ".summary-row{align-items:flex-start;}",
    ".detail-grid{align-items:start;}",
    ".summary-copy h2,.summary-copy p,.detail-block p,.detail-block li,.detail-block span,blockquote,cite{overflow-wrap:anywhere;word-break:break-word;}",
    "#ayuSummary{display:block;}"
  ].join("\n");
  document.head.append(s);
})();

window.fillCards = function (question, answer, payload) {
  const text = String(answer || "").trim();
  const data = payload && typeof payload === "object" ? payload : {};
  const sources = Array.isArray(data.sources) ? data.sources : [];
  const findings = Array.isArray(data.findings) ? data.findings : [];
  const refs = Array.isArray(data.classical_refs) ? data.classical_refs : [];
  const gaps = Array.isArray(data.gaps) ? data.gaps : [];

  const set = (id, value) => {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  };
  const firstSentence = (t) => (t ? t.split(/(?<=[.?।])\s+/)[0] || t : "");

  set("ayuTitle", question);
  if (refs.length) {
    set("ayuSummary", String(refs[0].text || "").slice(0, 400));
  } else {
    set("ayuSummary", "No classical passage is cleared for public display for this question yet.");
  }
  if (text.length >= 5) set("takeawayText", firstSentence(text));

  const rHead = document.querySelector("#research-view .summary-copy h2");
  const rText = document.querySelector("#research-view .summary-copy p");
  if (rHead) rHead.textContent = question;
  if (rText) rText.textContent = text || "No modern study was retrieved for this question.";

  const iconHTML = (name) => '<svg><use href="#icon-' + name + '"/></svg>';

  const checkList = document.querySelector("#research-view .check-list");
  if (checkList && payload) {
    checkList.innerHTML = "";
    if (findings.length) {
      findings.forEach((f) => {
        const li = document.createElement("li");
        li.innerHTML = iconHTML("check");
        const span = document.createElement("span");
        span.textContent = String(f && f.text ? f.text : "");
        li.append(span);
        checkList.append(li);
      });
    } else {
      const li = document.createElement("li");
      li.innerHTML = iconHTML("check");
      const span = document.createElement("span");
      span.textContent = "No reported result sentence was found in the retrieved sources.";
      li.append(span);
      checkList.append(li);
    }
  }

  const studyList = document.querySelector("#research-view .study-list");
  if (studyList && payload) {
    studyList.innerHTML = "";
    sources.forEach((s) => {
      const li = document.createElement("li");
      const strong = document.createElement("strong");
      const label = [s.journal, s.year].filter(Boolean).join(" \u00b7 ");
      strong.textContent = label || ("Source " + (s.number || ""));
      const span = document.createElement("span");
      span.textContent = String(s.title || "");
      li.append(strong, span);
      if (s.url) {
        const a = document.createElement("a");
        a.href = s.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = "Open source";
        a.style.cssText = "display:block;font-size:12px;color:#2563eb;";
        li.append(a);
      }
      studyList.append(li);
    });
  }

  const refBlock = document.getElementById("references");
  if (refBlock && payload) {
    refBlock.querySelectorAll("blockquote, cite, p.live-note").forEach((n) => n.remove());
    if (refs.length) {
      refs.forEach((r) => {
        const bq = document.createElement("blockquote");
        bq.textContent = String(r.text || "");
        const cite = document.createElement("cite");
        cite.textContent = "\u2014 " + [r.work, r.reference].filter(Boolean).join(", ");
        refBlock.append(bq, cite);
      });
    } else {
      const p = document.createElement("p");
      p.className = "live-note";
      p.style.cssText = "font-size:13px;color:#475569;margin:0;";
      p.textContent = "No classical passage is cleared for public display for this question yet.";
      refBlock.append(p);
    }
  }

  const gapList = document.querySelector("#research-gap ul");
  if (gapList && gaps.length) {
    gapList.innerHTML = "";
    gaps.forEach((g) => {
      const li = document.createElement("li");
      li.textContent = String(g);
      gapList.append(li);
    });
  }

  if (payload) {
    const small = document.querySelector(".card-heading--research small");
    if (small) small.remove();
  }
};

/* Left card ka "Rationale in Ayurveda" box -> live sources + licence */
(function () {
  const base = window.fillCards;
  window.fillCards = function (question, answer, payload) {
    base(question, answer, payload);
    if (!payload) return;
    const refs = Array.isArray(payload.classical_refs) ? payload.classical_refs : [];
    const list = document.querySelector("#ayurveda-view .dot-list");
    if (!list) return;
    const head = list.closest(".detail-block")?.querySelector("h3");
    if (head) {
      const svg = head.querySelector("svg");
      head.textContent = " Classical sources used";
      if (svg) head.prepend(svg);
    }
    list.innerHTML = "";
    if (!refs.length) {
      const li = document.createElement("li");
      li.textContent = "No classical source was used for this question.";
      list.append(li);
      return;
    }
    const seen = new Map();
    refs.forEach((r) => {
      const key = String(r.work || "Unknown");
      if (!seen.has(key)) seen.set(key, { licence: r.licence || "", attribution: r.attribution || "", n: 0 });
      seen.get(key).n += 1;
    });
    seen.forEach((v, work) => {
      const li = document.createElement("li");
      const strong = document.createElement("strong");
      strong.textContent = work + " (" + v.n + ")";
      li.append(strong);
      const small = document.createElement("div");
      small.style.cssText = "font-size:11px;color:#64748b;margin-top:2px;line-height:1.4;";
      small.textContent = [v.licence, v.attribution].filter(Boolean).join(" \u2014 ").slice(0, 220);
      li.append(small);
      list.append(li);
    });
  };
})();

/* sign-in popup band (CSS only) */
document.head.insertAdjacentHTML("beforeend", "<style>#signInOverlay{display:none !important;}.signin-art img{object-position:50% 18% !important;}body.signin-is-open{overflow:auto !important;}</style>");
