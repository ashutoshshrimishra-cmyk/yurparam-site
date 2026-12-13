window.fillCards = function (question, answer) {
  const text = String(answer || "").trim();
  if (text.length < 5) return;
  const set = (id, value) => {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  };
  const first = text.split(/(?<=[.!?।])\s+/)[0] || text;
  set("ayuTitle", question);
  set("ayuSummary", text);
  set("takeawayText", first);
  const grid = document.querySelector(".dashboard-grid");
  if (grid && !document.getElementById("liveNotice")) {
    const note = document.createElement("p");
    note.id = "liveNotice";
    note.style.cssText = "grid-column:1/-1;margin:0;font-size:12px;color:#475569;";
    note.textContent = "Summary and takeaway are live from AyurParam. References, studies and findings below are sample content.";
    grid.prepend(note);
  }
};
