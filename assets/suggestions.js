/* suggestions.js
 * Sample-question chips for the chat page (#suggestions), the explorer (#exploreChips) and the explorer chat drawer
 * (#drawerSuggestions). The list is assets/demo_questions.json, written by tools/check_demo_questions.mjs after each
 * question was run against the retrieval API: only questions that returned results are in it. If the file is missing
 * or has no questions, the chips already in the page stay as they are.
 */
(function () {
  "use strict";
  var D = document;
  var SHOW = 6;

  function load() {
    return fetch("/assets/demo_questions.json", { cache: "no-cache" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; });
  }

  function clean(data) {
    var rows = data && Array.isArray(data.questions) ? data.questions : [];
    return rows
      .map(function (row) { return row && typeof row.q === "string" ? row.q.trim() : ""; })
      .filter(function (q, i, all) { return q && q.length <= 300 && all.indexOf(q) === i; });
  }

  function button(cls, text) {
    var b = D.createElement("button");
    b.type = "button";
    b.className = cls;
    b.textContent = text;
    return b;
  }

  function toggle(label, onClick) {
    var b = button("demo-chips-more", label);
    b.addEventListener("click", onClick);
    return b;
  }

  // Chat page: buttons use the page's own delegated click handler. The "more" button sits outside #suggestions.
  function chatPage(box, questions) {
    var expanded = false;
    var more = null;
    function paint() {
      while (box.firstChild) box.removeChild(box.firstChild);
      questions.slice(0, expanded ? questions.length : SHOW).forEach(function (q) { box.appendChild(button("suggestion", q)); });
      if (more) more.textContent = expanded ? "Show fewer questions" : "More sample questions (" + (questions.length - SHOW) + ")";
    }
    if (questions.length > SHOW) {
      more = toggle("", function () { expanded = !expanded; paint(); });
      // The chat page does not load lanes.css; style the button here and hide it with the chips after the first question.
      more.style.cssText = "margin:0 0 18px 69px;padding:0;border:0;background:none;font:inherit;font-size:12px;color:#87552c;text-decoration:underline;cursor:pointer;";
      box.parentNode.insertBefore(more, box.nextSibling);
      new MutationObserver(function () { more.hidden = box.hidden; }).observe(box, { attributes: true, attributeFilter: ["hidden"] });
    }
    paint();
  }

  // Explorer: put the question in the ask strip and submit it, the same path as typing it.
  function explorer(box, questions) {
    var ask = D.getElementById("askInput");
    var form = D.getElementById("askStrip");
    if (!ask || !form) return;
    var expanded = false;
    var row = D.createElement("div");
    row.className = "demo-chips-row";
    var title = D.createElement("p");
    title.className = "demo-chips-title";
    title.textContent = "Sample questions (each returned results when tested)";
    box.appendChild(title);
    box.appendChild(row);
    function paint() {
      while (row.firstChild) row.removeChild(row.firstChild);
      questions.slice(0, expanded ? questions.length : SHOW).forEach(function (q) {
        var b = button("demo-chip", q);
        b.addEventListener("click", function () { ask.value = q; form.requestSubmit(); });
        row.appendChild(b);
      });
      if (questions.length > SHOW) {
        row.appendChild(toggle(expanded ? "Show fewer" : "More questions (" + (questions.length - SHOW) + ")", function () { expanded = !expanded; paint(); }));
      }
    }
    paint();
    box.hidden = false;
  }

  // Explorer chat drawer: same measured list; clicking sends it through the drawer's own form.
  function drawer(box, questions) {
    var input = D.getElementById("drawerChatInput");
    var form = D.getElementById("drawerChatForm");
    if (!input || !form) return;
    var old = box.querySelectorAll("[data-chat-prompt]");
    Array.prototype.forEach.call(old, function (b) { b.parentNode.removeChild(b); });
    box.classList.add("is-demo");
    questions.slice(0, 8).forEach(function (q) {
      var b = button("", q);
      b.addEventListener("click", function () { input.value = q; form.requestSubmit(); });
      box.appendChild(b);
    });
  }

  load().then(function (data) {
    var questions = clean(data);
    if (!questions.length) return;
    var chat = D.getElementById("suggestions");
    var chips = D.getElementById("exploreChips");
    var side = D.getElementById("drawerSuggestions");
    if (chat) chatPage(chat, questions);
    if (chips) explorer(chips, questions);
    if (side) drawer(side, questions);
  });
})();
