(() => {
  "use strict";

  const tabButtons = Array.from(document.querySelectorAll("[data-tab]"));
  const tabPanels = Array.from(document.querySelectorAll(".tab-panel"));
  const sidebar = document.querySelector("#sidebar");
  const menuButton = document.querySelector("#menuButton");
  const sidebarScrim = document.querySelector("#sidebarScrim");
  const toast = document.querySelector("#toast");
  const chatLauncher = document.querySelector("#chatLauncher");
  const chatBackdrop = document.querySelector("#chatBackdrop");
  const chatCloseButton = document.querySelector("#chatCloseButton");
  const drawerChatForm = document.querySelector("#drawerChatForm");
  const drawerChatInput = document.querySelector("#drawerChatInput");
  const drawerSendButton = document.querySelector("#drawerSendButton");
  const chatThread = document.querySelector("#chatThread");
  const drawerSuggestions = document.querySelector("#drawerSuggestions");
  const askTrigger = document.querySelector("#askTrigger");
  const askStrip = document.querySelector("#askStrip");
  const askInput = document.querySelector("#askInput");
  const askSearchButton = askStrip?.querySelector('[type="submit"]');
  const askAnswerDialog = document.querySelector("#askAnswerDialog");
  const askAnswerClose = document.querySelector("#askAnswerClose");
  const askAnswerQuestion = document.querySelector("#askAnswerQuestion");
  const askAnswerProgress = document.querySelector("#askAnswerProgress");
  const askAnswerContent = document.querySelector("#askAnswerContent");
  const askStripInner = askStrip?.querySelector(".ask-strip-inner");
  const askMeasureContext = document.createElement("canvas").getContext("2d");
  const desktopLayout = window.matchMedia("(min-width: 821px)");
  const askDuration = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--ask-duration")) || 800;
  const askEdgeMargin = 16; // gap kept between the grown strip and the right edge of the screen
  const askTextSlack = 32; // room for the caret and the native clear button
  const askGrowStep = 80;
  let toastTimer;
  let askBaseWidth = 0;
  let askClosingTimer;
  let askOpenedByKeyboard = false;
  let chatBackdropTimer;
  let chatPending = false;
  let askPending = false;
  let lastChatTrigger = chatLauncher;
  const chatTransitionDuration = 1500;

  function showToast(message) {
    window.clearTimeout(toastTimer);
    toast.textContent = message;
    toast.classList.add("is-visible");
    toastTimer = window.setTimeout(() => {
      toast.classList.remove("is-visible");
    }, 3200);
  }

  function activateTab(tabName, moveFocus = false) {
    const selectedButton = tabButtons.find((button) => button.dataset.tab === tabName);
    const selectedPanel = document.querySelector(`#panel-${tabName}`);

    if (!selectedButton || !selectedPanel) return;

    tabButtons.forEach((button) => {
      const isSelected = button === selectedButton;
      button.classList.toggle("is-active", isSelected);
      button.setAttribute("aria-selected", String(isSelected));
      button.tabIndex = isSelected ? 0 : -1;
    });

    tabPanels.forEach((panel) => {
      panel.hidden = panel !== selectedPanel;
    });

    if (moveFocus) selectedButton.focus();
  }

  function syncBodyScroll() {
    const sidebarOpen = sidebar?.classList.contains("is-open");
    const chatOpen = document.body.classList.contains("chat-is-open");
    document.body.style.overflow = sidebarOpen || chatOpen ? "hidden" : "";
  }

  function setSidebar(open) {
    sidebar.classList.toggle("is-open", open);
    menuButton?.setAttribute("aria-expanded", String(open));
    if (sidebarScrim) sidebarScrim.hidden = !open;
    syncBodyScroll();
  }

  function isAskOpen() {
    return document.body.classList.contains("ask-is-open");
  }

  // Anchors the strip to the Ask a Question row. Layout offsets are used (not bounding boxes)
  // so the result does not change while the sidebar or the item is mid-transition.
  function placeAskStrip() {
    const root = document.body.style;

    if (!desktopLayout.matches) {
      ["--ask-top", "--ask-left", "--ask-height", "--ask-slide"].forEach((name) => root.removeProperty(name));
      return;
    }

    const nav = askTrigger.offsetParent;
    const top = sidebar.getBoundingClientRect().top + nav.offsetTop + askTrigger.offsetTop - sidebar.scrollTop;
    const triggerRight = nav.offsetLeft + askTrigger.offsetLeft + askTrigger.offsetWidth;

    root.setProperty("--ask-top", `${top}px`);
    root.setProperty("--ask-left", `${sidebar.offsetWidth}px`);
    root.setProperty("--ask-height", `${askTrigger.offsetHeight}px`);
    root.setProperty("--ask-slide", `${Math.max(0, sidebar.clientWidth - triggerRight)}px`);
  }

  // The strip's resting width comes from CSS. Reading it back from the inner row avoids
  // duplicating those numbers here. Called while the override is cleared (strip closed or on resize).
  function measureAskBase() {
    askStrip.style.removeProperty("--ask-width");
    return askStripInner.offsetWidth;
  }

  function measureAskText(text) {
    const style = getComputedStyle(askInput);
    askMeasureContext.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    return askMeasureContext.measureText(text).width;
  }

  // Grows the strip toward the right edge of the visible screen as the text gets longer, in
  // steps so the Search button is not nudged on every keystroke, and shrinks it back when text is removed.
  function fitAskStrip({ animate = false } = {}) {
    const left = askStrip.getBoundingClientRect().left;
    const max = Math.max(askBaseWidth, document.documentElement.clientWidth - left - askEdgeMargin);
    const chrome = askStripInner.offsetWidth - askInput.clientWidth;
    const needed = chrome + measureAskText(askInput.value) + askTextSlack;
    const stepped = Math.ceil(needed / askGrowStep) * askGrowStep;
    const target = Math.min(max, Math.max(askBaseWidth, stepped));

    if (animate) askStrip.style.setProperty("--ask-width-duration", "240ms");

    if (target === askBaseWidth) askStrip.style.removeProperty("--ask-width");
    else askStrip.style.setProperty("--ask-width", `${target}px`);
  }

  function setAskStrip(open, { restoreFocus = false } = {}) {
    if (open === isAskOpen()) return;

    window.clearTimeout(askClosingTimer);

    if (open) {
      setSidebar(false);
      placeAskStrip();
      askStrip.style.removeProperty("--ask-width-duration");
      askBaseWidth = measureAskBase();
      fitAskStrip();
      document.body.classList.remove("ask-closing");
    } else {
      // Retract at the full opening pace, and keep the sidebar open until the strip is
      // completely back inside it. Only then is the typed-width override cleared.
      askStrip.style.removeProperty("--ask-width-duration");
      document.body.classList.add("ask-closing");
      askClosingTimer = window.setTimeout(() => {
        document.body.classList.remove("ask-closing");
        askStrip.style.removeProperty("--ask-width");
      }, askDuration + 60);
    }

    document.body.classList.toggle("ask-is-open", open);
    askTrigger?.setAttribute("aria-expanded", String(open));

    if (open) {
      askInput?.focus({ preventScroll: true });
    } else if (restoreFocus) {
      // Keyboard users get their place back. After a mouse open, just drop focus so the
      // hover sidebar is free to slide away instead of staying pinned by a focused item.
      if (askOpenedByKeyboard) askTrigger?.focus({ preventScroll: true });
      else if (askStrip.contains(document.activeElement)) document.activeElement.blur();
    }
  }

  function setChatDrawer(open, trigger = chatLauncher) {
    window.clearTimeout(chatBackdropTimer);

    if (open) {
      setSidebar(false);
      setAskStrip(false);
      lastChatTrigger = trigger ?? chatLauncher;
      if (chatBackdrop) {
        chatBackdrop.hidden = false;
        void chatBackdrop.offsetWidth;
      }
    }

    document.body.classList.toggle("chat-is-open", open);
    chatLauncher?.setAttribute("aria-expanded", String(open));

    if (!open && chatBackdrop) {
      chatBackdropTimer = window.setTimeout(() => {
        if (!document.body.classList.contains("chat-is-open")) chatBackdrop.hidden = true;
      }, chatTransitionDuration);
    }

    syncBodyScroll();

    window.setTimeout(() => {
      if (open) drawerChatInput?.focus();
      else lastChatTrigger?.focus();
    }, chatTransitionDuration);
  }

  function scrollChatToEnd() {
    if (!chatThread) return;
    const content = chatThread.closest(".chat-drawer-content");
    if (content) content.scrollTop = content.scrollHeight;
  }

  // While text is being written the chat follows it, unless the reader has scrolled up to read something else.
  function followWriting() {
    const content = chatThread?.closest(".chat-drawer-content");
    if (content && content.scrollHeight - content.scrollTop - content.clientHeight < 140) content.scrollTop = content.scrollHeight;
  }

  // Writes an element out word by word, the way a person types. Lists, tables and verses appear whole, in their turn.
  // A click on the message, or a system setting for less motion, shows everything at once. The text is already complete:
  // this only shows it.
  async function writeOut(...elements) {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches || document.hidden) { scrollChatToEnd(); return; }
    const jobs = elements.filter(Boolean).map((element) => {
      const typed = element.matches("p");
      const texts = [];
      if (typed) {
        const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) texts.push({ node: walker.currentNode, words: walker.currentNode.data.match(/\s*\S+|\s+$/g) || [] });
        texts.forEach(({ node }) => { node.data = ""; });
      }
      element.hidden = true;
      return { element, typed, texts };
    });
    const total = jobs.reduce((sum, job) => sum + job.texts.reduce((n, t) => n + t.words.length, 0), 0);
    const perTick = Math.max(1, Math.ceil(total / 260));   // a long answer is written faster: about 8 seconds at most
    const message = elements[0]?.closest(".drawer-message");
    let skip = false;
    const stop = () => { skip = true; };
    message?.addEventListener("click", stop, { once: true });
    let count = 0;
    for (const { element, typed, texts } of jobs) {
      element.hidden = false;
      if (typed) element.classList.add("is-writing");
      for (const { node, words } of texts) {
        for (const word of words) {
          node.data += word;
          count += 1;
          if (!skip && !document.hidden && count % perTick === 0) { followWriting(); await new Promise((resolve) => window.setTimeout(resolve, 30)); }
        }
      }
      element.classList.remove("is-writing");
      if (!skip) followWriting();
    }
    message?.removeEventListener("click", stop);
    followWriting();
  }

  function createAssistantAvatar() {
    const avatar = document.createElement("span");
    avatar.className = "drawer-avatar";
    avatar.setAttribute("aria-hidden", "true");
    const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#icon-lotus");
    icon.append(use);
    avatar.append(icon);
    return avatar;
  }

  function appendChatMessage(text, type) {
    const message = document.createElement("article");
    message.className = `drawer-message drawer-message--${type}`;

    if (type !== "user") message.append(createAssistantAvatar());

    const bubble = document.createElement("div");
    const paragraph = document.createElement("p");
    paragraph.textContent = text;
    bubble.append(paragraph);
    message.append(bubble);
    chatThread.append(message);
    scrollChatToEnd();
    return message;
  }

  // An answer in the chat with its sources: AyurParam's text, where each [n] is a link to source n, then the classical
  // verses (each opens to show the verse itself) and the studies (each links to its own PubMed, DOI or journal page).
  // Links come only from the record's own fields; a record without one is shown as plain text.
  const httpsOnly = (value) => {
    try { const url = new URL(String(value || "")); return url.protocol === "https:" ? url.href : ""; } catch { return ""; }
  };
  function studyLink(item) {
    const pmid = String(item.pmid || "").replace(/\D/g, "");
    const doi = String(item.doi || "").trim();
    if (pmid) return `https://pubmed.ncbi.nlm.nih.gov/${pmid}/`;
    if (/^10\.\d{4,9}\/\S+$/.test(doi)) return `https://doi.org/${encodeURI(doi)}`;
    return httpsOnly(item.url);
  }
  function anchorTo(href, label, title) {
    const a = document.createElement("a");
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = label;
    if (title) a.title = title;
    return a;
  }
  // api/chat.mjs runs AyurParam's answer past the sentence check and, when no sentence matches the retrieved passages,
  // it withholds the text into model_text and writes MODEL_UNCHECKED_LINE into answer. This panel showed model_text and
  // dropped that warning, so an answer the check had rejected was read as though the verses below supported it.
  const WRITING_NOTE = "Being written now, and not checked yet. Sentences the check cannot support are removed, and any "
    + "classical reference the search did not retrieve is taken out, so what settles here may be shorter than this.";
  const STOPPED_ANSWER_NOTE = "You stopped the answer before it could be checked, so it is not shown. The verses and "
    + "studies that were found are below.";

  const UNCHECKED_ANSWER_NOTE =
    "AyurParam wrote this answer, and it could not be checked against the verses and studies listed below. "
    + "Those references may not support what it says.";

  // "Nothing was found" and "something was found and set aside" are different facts, and this panel stated the first
  // for both. api/topic.mjs drops a retrieved study when it matched a word of the question but is about another
  // topic, and records that in payload.search_stats; say which of the two actually happened.
  function noStudyLine(payload) {
    const stats = (payload && typeof payload.search_stats === "object" && payload.search_stats) || {};
    const setAside = Number.isInteger(stats.studies_off_topic) ? stats.studies_off_topic : 0;
    // "in the sources that were searched" is the whole claim this page can make. The modern index is a pilot subset of
    // Europe PMC, so a bare "no modern study was found" reads as "no research exists", which it never checked.
    if (setAside < 1) return "No modern study for this question was found in the sources that were searched.";
    return setAside === 1
      ? "One study matched a word of your question but was about another topic, so it is not shown."
      : `${setAside} studies matched a word of your question but were about another topic, so they are not shown.`;
  }

  function numberedSources(payload) {
    const studies = (Array.isArray(payload.sources) ? payload.sources : []).filter((item) => item && typeof item === "object");
    const verses = (Array.isArray(payload.classical_refs) ? payload.classical_refs : []).filter((item) => item && typeof item === "object");
    // Keyed by the number AyurParam was given; shown as the position in the list (1, 2, 3 …) so no number is skipped.
    const byNumber = new Map();
    studies.forEach((item, index) => byNumber.set(Number.isInteger(item.number) ? item.number : index + 1, { kind: "study", item, index, shown: index + 1 }));
    verses.forEach((item, index) => byNumber.set(studies.length + index + 1, { kind: "verse", item, index, shown: studies.length + index + 1 }));
    return { studies, verses, byNumber };
  }
  // One answer in the approved layout (owner's spec, 25 Dec):
  //   Question / Answer: According to Ayurveda (verses) / According to Modern Science (studies) /
  //   References: Ayurveda References [1..V], Modern Science References [V+1..], each clickable / chips for key terms.
  // Every reference line uses only the record's own fields; a missing field is left out, never filled in.
  function authorsShort(value) {
    const names = String(value || "").split(/\s*[,;]\s*/).filter(Boolean);
    if (!names.length) return "";
    return names.length > 1 ? `${names[0]} et al.` : names[0];
  }
  function studyReference(item) {
    const parts = [];
    const who = authorsShort(item.authors);
    parts.push(`${who ? `${who} ` : ""}${item.year ? `(${item.year}). ` : who ? ". " : ""}`.replace(/\s+\.\s$/, ". "));
    parts.push(`${String(item.title || "Study").replace(/\.\s*$/, "")}.`);
    if (item.journal) parts.push(` ${String(item.journal).replace(/\.\s*$/, "")}.`);
    if (item.doi) parts.push(` DOI: ${item.doi}`);
    else if (item.pmid) parts.push(` PMID: ${String(item.pmid).replace(/\D/g, "")}`);
    return parts.join("").replace(/\s+/g, " ").trim();
  }
  function verseReference(item) {
    const where = [item.work, item.reference].filter(Boolean).join(", ") || "Classical verse";
    return item.gist ? `${where} – ${item.gist}` : where;
  }
  const STUDY_KIND_WORDS = { "Randomised trial": "A randomised trial", "Clinical study": "A clinical study", "Systematic review": "A systematic review",
    Review: "A review", "Laboratory study": "A laboratory study", "Case report": "A case report", Survey: "A survey", "Protocol (no results yet)": "A trial protocol (no results yet)",
    "Editorial or guideline": "An editorial", "Biography or history": "A historical article", Study: "A study" };
  // Key terms of the answer for the chips: Sanskrit words with their diacritics, and the words in brackets after a gloss.
  const NOT_TERMS = /^(carakasa|susrutasa|astangah|sutrasth|nidanasth|sarirasth|cikitsasth|kalpasth|uttaratantra|siddhisth|vimanasth|indriyasth)/;
  function keyTerms(text, verses) {
    const fold = (w) => w.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
    const found = [];
    const add = (word) => {
      const w = String(word || "").replace(/^[^\p{L}]+|[^\p{L}\p{M}]+$/gu, "");
      if (w.length < 4 || NOT_TERMS.test(fold(w)) || found.some((f) => fold(f) === fold(w))) return;
      found.push(w.charAt(0).toUpperCase() + w.slice(1));
    };
    // A gloss in brackets after an English word ("supports of life (Trayopastambha)") names the term first.
    (String(text).match(/\(([\p{L}\p{M}]+)\)/gu) || []).forEach((m) => add(m.slice(1, -1)));
    (String(text).match(/[\p{L}\p{M}]*[āīūṛṝḷṃḥṅñṭḍṇśṣĀĪŪṚṂḤṄÑṬḌṆŚṢ][\p{L}\p{M}]*/gu) || []).forEach(add);
    verses.forEach((v) => (String(v.gist || "").match(/\(([^)]+)\)/g) || []).forEach((m) => add(m.slice(1, -1).split(" ").pop())));
    // Terms the answer names in plain spelling, with no accents and no gloss in brackets: "The three doshas are Vata,
    // Pitta and Kapha" offered no chip at all, so the previous question's chips stayed on screen. Same list of concepts
    // the research mentor uses, so no second list of terms is kept.
    (String(text).match(new RegExp(CONCEPTS.source, "gi")) || []).forEach(add);
    return found.slice(0, 4);
  }

  // Same rule as wantedSides in api/topic.mjs: "only Ayurveda" / "modern science mat batao" hides Modern Science, and the
  // other way round. Both sides when the question says neither.
  const NO_MODERN = /\b(only|sirf|just|keval|bas)\s+(an?\s+)?(ayurved\w*|classical|shastra\w*)|\b(no|without|not|exclude|skip|bina)\s+(any\s+)?modern|\bmodern\s+(science\s+|research\s+|studies\s+)?(mat|nahi|nahin|nhi|na|not|ko\s+chhod\w*)\b/i;
  const NO_AYURVEDA = /\b(only|sirf|just|keval|bas)\s+(the\s+)?(modern|science|scientific|research)\b|\b(no|without|not|exclude|skip|bina)\s+(any\s+)?ayurved\w*|\bayurved\w*\s+(mat|nahi|nahin|nhi|na|not)\b/i;
  const DEPTH = /\b(deep|deeply|depth|in[- ]depth|details?|detailed|elaborat\w*|thorough\w*|explain (fully|completely|everything)|vistar|vistaar|vistrit|vishtar|poora|pura samjha\w*)\b|विस्तार|विस्तृत/i;
  function wantedSides(question) {
    const noModern = NO_MODERN.test(String(question || ""));
    const noAyurveda = NO_AYURVEDA.test(String(question || ""));
    return noModern && noAyurveda ? { ayurveda: true, modern: true } : { ayurveda: !noAyurveda, modern: !noModern };
  }

  // Where to look next, when this page has no direct proof for a side of the question. These are searches on the public
  // sites, already filled in with the topic; they are directions, not references, and are never numbered like one.
  function placesToLook(topic, { classical = true, modern = true } = {}) {
    const q = encodeURIComponent(String(topic).slice(0, 80));
    const places = [];
    if (classical) {
      places.push(["https://sushrutaproject.github.io/eTexts/search/", "eTexts search", `Seven classical texts with commentaries. Search the Sanskrit word for "${topic}" and note the chapter and verse.`]);
      places.push(["https://niimh.res.in/ebooks/madhavanidana/", "Mādhavanidāna, e-Samhita (NIIMH)", "The government edition of the classical text on diagnosis. Useful when the topic is a disease."]);
    }
    if (modern) {
      places.push([`https://pubmed.ncbi.nlm.nih.gov/?term=${q}%20ayurveda`, "PubMed", "Published papers. Try the Sanskrit name first, then the plain English word."]);
      places.push([`https://europepmc.org/search?query=${q}%20ayurveda`, "Europe PMC", "Papers with free full text, and preprints."]);
      places.push(["https://ctri.nic.in/Clinicaltrials/advancesearchmain.php", "CTRI", `Trials registered in India, also the unpublished ones. Write "${topic}" under Keyword and choose Ayurveda as the type of study.`]);
      places.push([`https://clinicaltrials.gov/search?term=${q}`, "ClinicalTrials.gov", "Trials registered in other countries."]);
    }
    return places;
  }

  function lookNext(body, topic, sides) {
    const places = placesToLook(topic, sides);
    if (!places.length) return;
    const head = document.createElement("p");
    head.className = "drawer-answer-label";
    head.textContent = "Where to look next";
    const list = document.createElement("ul");
    list.className = "drawer-ref-list drawer-look";
    places.forEach(([href, name, why]) => {
      const li = document.createElement("li");
      li.append(anchorTo(href, name), document.createTextNode(`: ${why}`));
      list.append(li);
    });
    body.append(head, list);
  }

  // Which text or person came first is a point of history that the passages found cannot prove, so such a claim is not shown.
  function claimsFirst(sentence) {
    return /\b(first|earliest|oldest|originally)\b/i.test(sentence) && /\b(texts?|treatises?|samhitas?|books?|classics?|authors?|nidanam?|caraka|charaka|sushruta|suśruta|vagbhata|madhava)\b/i.test(sentence.normalize("NFD").replace(/\p{M}/gu, ""));
  }
  // "This has not been studied" with no source is not a finding either: the directions say it from what a search returned.
  function claimsGap(sentence) {
    return !/\[\d/.test(sentence) && /\b(?:not|never|yet to|hardly|scarcely) (?:yet )?(?:been |be )?(?:fully |well |adequately |extensively )?(?:studied|explored|investigated|researched)\b|\b(?:area|areas|subject) of (?:ongoing|further|future|current) (?:research|study|investigation)\b|\b(?:further|more) (?:research|studies) (?:is|are) (?:needed|required)\b/i.test(sentence);
  }
  function asksFirst(question) {
    return /\b(which|what|who|kis|kaun)\b/i.test(question || "") && claimsFirst(question || "");
  }

  // "What is Kunapajala?" with no source at all, for a word none of our lists knows: a meaning written from general
  // knowledge is too often wrong, so the reader gets the way to find it instead.
  function unknownWord(question, payload) {
    if ((payload.sources || []).length || (payload.classical_refs || []).length || payload.topic_words) return false;
    if (!/^\s*(what (is|are|does)|meaning of|define|explain)\b|\bkya (hai|hota|hoti)\b|\bmeaning\b/i.test(question)) return false;
    const topic = projectTitle(question);
    if (DISEASES.test(topic) || CONCEPTS.test(topic)) return false;
    const words = topic.toLowerCase().split(/\s+/);
    return words.length <= 2 && !Object.keys(TOPIC_FAMILY).some((key) => words.some((w) => namesTopic(w, key)));
  }

  // No verse, no study and no written answer: the reader still gets a way to research the question.
  function appendDirection(question) {
    const topic = projectTitle(question);
    const message = document.createElement("article");
    message.className = "drawer-message drawer-message--assistant";
    message.append(createAssistantAvatar());
    const bubble = document.createElement("div");
    bubble.className = "drawer-answer";
    const say = (words) => { const p = document.createElement("p"); p.className = "drawer-answer-text"; p.textContent = words; bubble.append(p); };
    say(`I do not have a verse or a paper on "${topic}" yet, so I will not guess. Here is how to research it.`);
    say("1. Find the classical term: write down its Sanskrit name and the chapter where it is described.");
    say("2. Find the papers: for each one, note who was studied, what was given and what was measured.");
    say("3. Compare the two. What the text describes and no paper has measured is a possible research gap.");
    lookNext(bubble, topic);
    message.append(bubble);
    chatThread.append(message);
    return writeOut(...bubble.children);
  }

  function appendAnswer(text, payload, question) {
    payload = payload || {};
    // One side only when the reader asked for it: the other side's sources are left out before numbering.
    const sides = wantedSides(question);
    const citedVerseOnly = (sentence, p) => {
      const nums = (sentence.match(/\[(\d+(?:\s*[,–-]\s*\d+)*)\]/g) || []).flatMap((m) => m.slice(1, -1).split(/\s*[,–-]\s*/).map(Number));
      const studiesCount = (p.sources || []).length;
      return nums.length > 0 && nums.every((n) => n > studiesCount);
    };
    if (!sides.ayurveda) {
      // Drop AyurParam's sentences that cite only verses, then the verses themselves.
      text = String(text || "").split(/(?<=[.!?])\s+/).filter((t) => !citedVerseOnly(t, payload)).join(" ");
      payload = { ...payload, classical_refs: [] };
    }
    if (!sides.modern) payload = { ...payload, sources: [] };
    const message = document.createElement("article");
    message.className = "drawer-message drawer-message--assistant";
    message.append(createAssistantAvatar());
    const bubble = document.createElement("div");
    bubble.className = "drawer-answer";
    const { studies, verses, byNumber } = numberedSources(payload);
    // Shown numbers: Ayurveda first (1..V), then the studies (V+1..). byNumber keeps the numbers AyurParam was given.
    byNumber.forEach((entry) => { entry.shown = entry.kind === "verse" ? entry.index + 1 : verses.length + entry.index + 1; });
    const verseItems = [];
    const searchDown = payload.research_status === "unavailable";
    const SEARCH_DOWN = "The reference search did not answer this time, so nothing is listed. Please ask again in a minute.";

    const label = (words, className) => {
      const p = document.createElement("p");
      p.className = className;
      p.textContent = words;
      bubble.append(p);
    };
    // A paragraph whose [n] become small links: a study opens its page, a verse opens in the list below.
    const citedParagraph = (sentence) => {
      const p = document.createElement("p");
      p.className = "drawer-answer-text";
      sentence.split(/(\[\d+(?:\s*[,–-]\s*\d+)*\])/).forEach((part) => {
        const cite = part.match(/^\[(.+)\]$/);
        if (!cite) { if (part) p.append(document.createTextNode(part)); return; }
        const known = cite[1].split(/\s*[,–-]\s*/).map(Number).filter((n) => byNumber.has(n));
        // "[1, 2]": one pair of brackets, each number its own link.
        if (known.length) p.append(document.createTextNode("["));
        known.forEach((n, k) => {
          if (k) p.append(document.createTextNode(", "));
          const entry = byNumber.get(n);
          const mark = `${entry.shown}`;
          if (entry.kind === "study") {
            const href = studyLink(entry.item);
            p.append(href ? anchorTo(href, mark, entry.item.title || "") : document.createTextNode(mark));
          } else {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "drawer-cite";
            button.textContent = mark;
            button.addEventListener("click", () => {
              const target = verseItems[entry.index];
              if (target) { target.open = true; target.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
            });
            p.append(button);
          }
        });
        if (known.length) p.append(document.createTextNode("]"));
      });
      bubble.append(p);
    };

    // AyurParam's sentences: those that cite a study go under Modern Science, all others under Ayurveda.
    const tidy = String(text || "").trim()
      .replace(/\s*\[(\d+(?:\s*[,–-]\s*\d+)*)\]/g, (all, inner) => (inner.split(/\s*[,–-]\s*/).some((n) => byNumber.has(Number(n))) ? all : ""))
      .replace(/\s+([.,;:!?])/g, "$1");
    // Split into sentences; a "sentence" that is only a number ("0.") is model noise and is dropped.
    const sentences = (tidy ? tidy.split(/(?<=[.!?])\s+(?=[A-Z\[(\d])/) : []).filter((s) => !/^\W*\d{1,3}\W*$/.test(s) && !claimsFirst(s) && !claimsGap(s));
    const citesStudy = (s) => (s.match(/\[(\d+(?:\s*[,–-]\s*\d+)*)\]/g) || []).some((m) => m.slice(1, -1).split(/\s*[,–-]\s*/)
      .some((n) => (byNumber.get(Number(n)) || {}).kind === "study"));
    const ayurveda = sentences.filter((s) => !citesStudy(s));
    const modern = sentences.filter(citesStudy);
    const numberOf = (kind, index) => [...byNumber.entries()].find(([, e]) => e.kind === kind && e.index === index)?.[0];

    // A chat answer: no "Question:" or "Answer:" labels (the question is already in the user's own bubble).
    // The caution goes first, so it is read before the answer it is about rather than after it.
    if (payload && payload.model_status === "unchecked") label(UNCHECKED_ANSWER_NOTE, "drawer-unchecked");
    // Stopped while it was being written: nothing was checked, so nothing written is shown and the reason is given.
    else if (payload && payload.model_status === "stopped") label(STOPPED_ANSWER_NOTE, "drawer-unchecked");
    // A classical reference the search did not retrieve was taken out of the answer: say so where the answer is.
    if (payload && payload.citation_note) label(payload.citation_note, "drawer-unchecked");

    // With no verse and no study nothing may be called "according to Ayurveda": the caution comes first.
    const unsourced = !verses.length && !studies.length && !searchDown && question;
    if (unsourced) {
      label("General explanation, not taken from a source. Check it before you use it.", "drawer-ref-head drawer-ref-head--first");
      citedParagraph(sentences.join(" "));
      sides.ayurveda = false;
      sides.modern = false;
    }
    // Only the reader's own PDF behind the answer: it is named as that, not as Ayurveda or Modern Science.
    const onlyPdf = Boolean(payload?.pdf) && !studies.length && verses.every((v) => v.pdf);
    if (onlyPdf) sides.modern = false;
    if (sides.ayurveda) label(onlyPdf ? "From your PDF:" : "According to Ayurveda:", "drawer-ref-head drawer-ref-head--first");
    const citesVerse = (s) => (s.match(/\[(\d+(?:\s*[,–-]\s*\d+)*)\]/g) || []).some((m) => m.slice(1, -1).split(/\s*[,–-]\s*/)
      .some((n) => (byNumber.get(Number(n)) || {}).kind === "verse"));
    if (ayurveda.length && verses.length && !ayurveda.some(citesVerse)) {
      // AyurParam wrote from the verses but put no number on them: say which verses it read, so every line has its source.
      const nums = verses.slice(0, 6).map((v, i) => numberOf("verse", i)).filter(Boolean);
      ayurveda.push(`Passages found for this question: [${nums.join(", ")}].`);
    }
    // A chapter whose own summary was written from its verses is stated with its number.
    verses.forEach((v, i) => {
      if (v.chapter && /^Describes /.test(v.gist || "") && ayurveda.length) ayurveda.push(`${v.work} (${v.reference}) d${v.gist.slice(1).replace(/\.$/, "")} [${numberOf("verse", i)}].`);
    });
    if (asksFirst(question)) {
      const own = verses.findIndex((v) => v.chapter);
      ayurveda.push(`${own >= 0 ? `${verses[own].work} gives this disease a chapter of its own [${numberOf("verse", own)}]. ` : ""}Which text described it first is not confirmed by the sources found here; compare the older texts before you cite it.`);
    }
    if (!sides.ayurveda) { /* nothing on the Ayurveda side */ }
    else if (ayurveda.length) citedParagraph(ayurveda.join(" "));
    else if (payload?.pdf && !verses.some((v) => !v.pdf)) label("The written answer did not arrive this time. Press Send again to retry.", "drawer-ref-lead");
    else if (verses.length) verses.filter((v) => !v.pdf).slice(0, 3).forEach((v, i) => citedParagraph(`${[v.work, v.reference].filter(Boolean).join(", ")}${v.gist ? ` ${v.gist.charAt(0).toLowerCase()}${v.gist.slice(1)}`.replace(/\.$/, "") : " is the classical passage found for this question"} [${numberOf("verse", i)}].`));
    else label(searchDown ? SEARCH_DOWN : "No classical verse for this question was found in the sources that were searched.", "drawer-ref-lead");

    if (sides.modern) label("According to Modern Science:", `drawer-ref-head${sides.ayurveda ? "" : " drawer-ref-head--first"}`);
    if (!sides.modern) { /* nothing on the Modern Science side */ }
    else if ((sides.ayurveda ? modern : sentences).length) (sides.ayurveda ? modern : sentences).forEach((s) => citedParagraph(s));
    else if (studies.length) studies.slice(0, 3).forEach((s, i) => citedParagraph(`${STUDY_KIND_WORDS[studyKindOf(s)] || "A study"}${s.year ? ` (${s.year})` : ""} on this question: "${String(s.title || "").replace(/\.\s*$/, "")}" [${numberOf("study", i)}].`));
    else label(searchDown ? SEARCH_DOWN : noStudyLine(payload), "drawer-ref-lead");

    if (verses.length || studies.length) {
      label("References", "drawer-answer-label");
      if (verses.length) {
        label(onlyPdf ? "Your PDF" : payload?.pdf ? "Ayurveda References and your PDF" : "Ayurveda References", "drawer-ref-head");
        verses.slice(0, 6).forEach((item, index) => {
          const details = document.createElement("details");
          details.className = "drawer-ref";
          const summary = document.createElement("summary");
          summary.textContent = `[${index + 1}] ${verseReference(item)}`;
          details.append(summary);
          if (item.text) {
            const verse = document.createElement("p");
            verse.className = "drawer-verse";
            verse.lang = "sa";
            verse.textContent = item.text;
            details.append(verse);
          }
          const edition = httpsOnly(item.url);
          if (edition) details.append(anchorTo(edition, item.chapter ? "Read the chapter" : "Open the source edition"));
          bubble.append(details);
          verseItems[index] = details;
        });
      }
      if (studies.length) {
        label("Modern Science References", "drawer-ref-head");
        const list = document.createElement("ul");
        list.className = "drawer-ref-list";
        studies.slice(0, 6).forEach((item, index) => {
          const li = document.createElement("li");
          const words = `[${verses.length + index + 1}] ${studyReference(item)}`;
          const href = studyLink(item);
          li.append(href ? anchorTo(href, words) : document.createTextNode(words));
          list.append(li);
        });
        bubble.append(list);
      }
    }

    // Reference data from the harvested public databases. Deliberately NOT numbered: a number here would invite the
    // reader to read it as a citation supporting the answer, and nothing above rests on it. The note says so.
    const facts = Array.isArray(payload.facts) ? payload.facts.filter((f) => f && typeof f === "object") : [];
    if (facts.length) {
      label("Reference data", "drawer-ref-head");
      const why = document.createElement("p");
      why.className = "drawer-facts-note";
      why.textContent = payload.facts_note
        || "Reference data from public databases, shown with its source and licence. It is not evidence for anything above.";
      bubble.append(why);
      const list = document.createElement("ul");
      list.className = "drawer-ref-list drawer-facts";
      facts.slice(0, 6).forEach((fact) => {
        const li = document.createElement("li");
        const name = document.createElement("strong");
        name.textContent = fact.name || fact.id || "Record";
        li.append(name);
        // Only the record's own fields, each left out when the source did not give it.
        const bits = [fact.kind, fact.id, fact.formula, fact.rank, fact.status, fact.phase, fact.detail]
          .map((v) => (v === null || v === undefined ? "" : String(v).trim())).filter(Boolean);
        if (bits.length) li.append(document.createTextNode(` — ${bits.join(" · ")}`));
        const from = document.createElement("div");
        from.className = "drawer-facts-from";
        (Array.isArray(fact.sources) ? fact.sources : []).forEach((source, at) => {
          if (at) from.append(document.createTextNode(" · "));
          const words = source.name || source.source || "source";
          from.append(source.url ? anchorTo(source.url, words) : document.createTextNode(words));
          if (source.licence) from.append(document.createTextNode(` (${source.licence})`));
        });
        if (from.childNodes.length) li.append(from);
        list.append(li);
      });
      bubble.append(list);
    }

    // A side with no source: the answer stays, and the reader is told where to look for the proof.
    if (question && !payload.emergency && !(onlyPdf && !payload.directions?.length)) {
      const wanted = wantedSides(question);
      const missing = { classical: wanted.ayurveda && !verses.some((v) => !v.pdf), modern: wanted.modern && !studies.length };
      const about = payload.directions?.[0]?.term.plain || projectTitle(question);
      if (missing.classical || missing.modern) lookNext(bubble, about, missing);
    }
    // Different ways to go on from the PDF: each button runs its own new search in this chat.
    if (payload?.directions?.length) {
      label("Research directions from this text", "drawer-answer-label");
      payload.directions.forEach(({ term, text: why }) => {
        const card = document.createElement("div");
        card.className = "drawer-direction";
        const name = document.createElement("strong");
        name.textContent = term.iast;
        const line = document.createElement("p");
        line.textContent = why;
        const go = document.createElement("button");
        go.type = "button";
        go.textContent = "Explore this direction";
        go.addEventListener("click", () => submitChatQuestion(`What do the classical texts and studies say about ${term.plain}?`));
        card.append(name, line, go);
        bubble.append(card);
      });
    }
    // Keep this answer, or its topic: both go to this reader's own space.
    if (question && window.anvPersonal && (ayurveda.length || modern.length)) {
      const tools = document.createElement("div");
      tools.className = "drawer-tools";
      const keep = document.createElement("button");
      keep.type = "button";
      keep.textContent = "Save to My Notes";
      const copy = [...bubble.children].map((node) => node.textContent.trim()).filter(Boolean).join("\n");
      keep.addEventListener("click", () => {
        const done = window.anvPersonal.save(question, copy);
        keep.textContent = done ? "Saved in My Notes" : "Browser storage is full or off";
        keep.disabled = done;
      });
      tools.append(keep);
      if (window.anvPersonal.topic(question)) {
        const star = document.createElement("button");
        star.type = "button";
        const paint = () => { const t = window.anvPersonal.topic(question); star.textContent = `${t.on ? "★" : "☆"} ${t.label}`; star.setAttribute("aria-pressed", String(t.on)); star.title = t.on ? "Remove from favourites" : "Add to favourites"; };
        star.addEventListener("click", () => { window.anvPersonal.toggle(question); paint(); });
        paint();
        tools.append(star);
      }
      bubble.append(tools);
    }
    message.append(bubble);
    chatThread.append(message);
    const written = writeOut(...bubble.children);
    // Chips for the key terms: a tap asks about that term, as the next question in this chat.
    const terms = payload?.pdf ? [] : keyTerms(tidy, verses);
    written.then(() => {
      if (chatPending) return;
      // With no term of its own the chips used to be left as they were, so the last answer's terms sat under this one:
      // a question about the doshas offered "Learn about Ojokshaya" from the question before it. Stale chips read as
      // this answer's, so they go.
      if (!terms.length) { clearSuggestions(); return; }
      showSuggestions(terms.slice(0, 3).map((t) => ({
        label: `Learn about ${t}`,
        ask: `What is ${t} in Ayurveda?`
      })));
    });
    return written;
  }


  // ---------------------------------------------------------------------------------------------------------------
  // Research mentor. A research question (or a topic named after the greeting) starts a research project that the
  // mentor carries forward like a supervisor: it keeps a small research memory (topic, papers found, gaps, proposed
  // topics, decisions, open questions, next step) and sends it with every step, so follow-ups continue where the
  // discussion stopped. Each step is its own request (/api/mentor), so each gets AyurParam's whole time. The studies are
  // found by several searches, sorted into A direct, B indirect and C background, and listed from their own records.
  const RESEARCH_WORDS = /\b(research|phd|ph\.d|gaps?|thesis|investigat\w*|literature|unexplored|novel\w*|hypothes\w*|methodolog\w*|go\/no-go|no-go)\b|शोध|अनुसंधान|रिसर्च/i;
  const QUICK_START = /^(what|how|why|when|which|who|is|are|can|does|do|kya|kaise|kyon|kyu|kab|kaun)\b/i;
  const NEW_TOPIC = /^(new topic|start (a )?new|change (the )?topic|another topic)\b/i;
  const STAGES = [
    ["understanding", "Understanding the concept"],
    ["literature", "Literature review"],
    ["gaps", "Research gap identification"],
    ["hypothesis", "Hypothesis and PhD topics"],
    ["methodology", "Methodology design"],
    ["selection", "PhD topic decision"]
  ];
  // Words that belong to a topic, so a study can be judged directly relevant. Fixed list, not a model output.
  const TOPIC_FAMILY = {
    panchakarma: ["panchakarma", "pañcakarma", "panchkarma", "vamana", "virechana", "virecana", "basti", "vasti", "nasya", "raktamokshana", "snehana", "swedana", "svedana", "purgation", "emesis", "enema"],
    basti: ["basti", "vasti", "enema"], virechana: ["virechana", "virecana", "purgation"], vamana: ["vamana", "emesis"],
    rasayana: ["rasayana", "rasāyana", "rejuvenat", "ageing", "aging"], agni: ["agni", "digest"], ama: ["ama ", "āma"],
    prakriti: ["prakriti", "prakṛti", "constitution"], ojas: ["ojas", "immun"], dinacharya: ["dinacharya", "dinacarya", "daily routine", "circadian"],
    "brahma muhurta": ["brahma muhurta", "brahmamuhurta", "brāhme", "early rising", "early waking", "morning awakening", "wake time"]
  };
  // A disease is treated, a concept is measured, and a practice or herb is given: each needs its own gap and study.
  const DISEASES = /\b(?:amavata|vatarakta|sandhi(?:gata)?vata|gridhrasi|arsha?s?|swasa|sh[wv]asa|kasa|prameha|madhumeha|kush(?:th?|t)a|amlapitta|anidra|nidranasha|jwara|jvara|atisara|grahani|pandu|kamala|sthaulya|hridroga|unmada|apasmara|vandhyatva|ajirna|mandagni|agnimandya|vibandha|udara|shotha|visarpa|shitra|switra|yakshma|pratishyaya|shirashoola|shirahshula|ardhavabhedaka|pakshaghata|vatavyadhi|ashmari|mutrakrichra|arbuda|granthi|khalitya|palitya|timira|\w*itis|\w*emia|\w*osis|diabetes|asthma|obesity|insomnia|migraine|sciatica|psoriasis|eczema|cancer|hypertension|anxiety|depression|pcos|piles|gout|disease|disorder|syndrome|infertility|alopecia|cataract)\b/i;
  const CONCEPTS = /\b(?:agni|ama|ojas|tejas|prana|prakriti|vikriti|tri?dosha|dosha|vata|pitta|kapha|dhatus?|srotas|samprapti|shatkriyakala|kriyakala|virya|vipaka|prabhava|guna|rasa|nadi|mala)\b/i;
  const topicKind = (title) => (DISEASES.test(title) ? "disease" : CONCEPTS.test(title) ? "concept" : "practice");

  // Science words a researcher may name; the ones in their question join the study search and count for relevance.
  const SCIENCE = ["circadian", "melatonin", "cortisol", "chronotype", "sleep", "sunrise", "seasonal", "light exposure", "insomnia", "microbiome",
    "gut", "inflammation", "immun", "metabol", "glucose", "insulin", "cognit", "memory", "stress", "anxiety", "depress", "hormon", "ageing", "aging",
    "oxidative", "epigenet", "gene expression", "metabolom", "proteom", "eeg", "heart rate", "blood pressure", "obesity", "diabetes", "arthritis", "pain"];
  // Practices that belong to a topic: a study of one bears on the topic indirectly (B), not directly.
  const TOPIC_PRACTICES = { dinacharya: ["abhyanga", "gandusha", "oil pulling", "tongue scraping", "tooth brushing"] };
  const scienceTerms = (text) => SCIENCE.filter((t) => String(text).toLowerCase().includes(t));
  const STOP = new Set("about after also and are between can does explore find for from have identify into its more research study studies that the their them then these this topic topics what when where which with phd level three specific strong scientific potential remain insufficiently investigated".split(" "));
  let mentor = null;                 // the current research project
  let askedForTopic = true;          // the greeting asks which topic to investigate

  function editDistance(a, b) {
    let row = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i += 1) {
      const next = [i];
      for (let j = 1; j <= b.length; j += 1) next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      row = next;
    }
    return row[b.length];
  }

  // The known topic a word stands for, also when it is misspelt ("dincharya", "dinacharaya" → dinacharya).
  const LONG_TOPICS = [...Object.keys(TOPIC_FAMILY).filter((k) => k.length >= 8 && !k.includes(" ")), "ritucharya", "ashwagandha"];
  const spelledTopic = (word) => (word.length < 7 ? "" : LONG_TOPICS.find((k) => k[0] === word[0] && editDistance(word, k) <= 2) || "");
  const fixSpelling = (text) => String(text).replace(/[A-Za-z]{7,}/g, (w) => spelledTopic(w.toLowerCase()) || w);

  // A short topic name must be the whole word: "amavata" and "amalaki" are not "ama", "agnikarma" is not "agni".
  const namesTopic = (word, key) => (key.length < 6 ? word === key || word === `${key}s` : word.startsWith(key.slice(0, 5)));

  function topicTerms(topic) {
    const words = String(topic).toLowerCase().match(/[\p{L}\p{M}]+/gu) || [];
    const terms = new Set(words.filter((w) => w.length > 3 && !STOP.has(w)));
    for (const [key, family] of Object.entries(TOPIC_FAMILY)) if (words.some((w) => namesTopic(w, key))) family.forEach((t) => terms.add(t));
    return [...terms];
  }

  function studyKindOf(item) {
    const title = String(item?.title || "").toLowerCase();
    const type = String(item?.study_type || "").toLowerCase();
    if (/protocol/.test(title) || type === "protocol") return "Protocol (no results yet)";
    if (/editorial|commentary|perspective|opinion|letter|consort|reporting guideline/.test(title) || /editorial|comment|letter/.test(type)) return "Editorial or guideline";
    if (/\(\d{4}\s*[-–]\s*\d{4}\)|pioneer|biograph|obituary|tribute|histor/.test(title)) return "Biography or history";
    if (/systematic review|meta-analys|scoping review/.test(title) || /systematic|meta/.test(type)) return "Systematic review";
    if (/review|roadmap|overview/.test(title) || type === "review") return "Review";
    if (/randomi[sz]ed|controlled trial|\brct\b/.test(title) || /rct|randomized/.test(type)) return "Randomised trial";
    if (/cross[- ]sectional|survey|questionnaire|knowledge,? attitude/.test(title)) return "Survey";
    if (/trial|clinical (?:study|evaluation|efficacy)|pilot|feasibility|open[- ]label|observational/.test(title) || /trial|clinical/.test(type)) return "Clinical study";
    if (/case report|case series/.test(title) || /case/.test(type)) return "Case report";
    if (/\brats?\b|\bmice\b|in vitro|in vivo|animal/.test(title)) return "Laboratory study";
    return "Study";
  }

  // A: about the topic itself. B: Ayurveda research that bears on it indirectly. C: background (history, editorials,
  // reporting guidelines). Anything else is not about this topic and is left out.
  function relevanceOf(item, terms, science) {
    const title = ` ${String(item?.title || "").toLowerCase()} `;
    const kind = studyKindOf(item);
    const onTopic = terms.some((t) => title.includes(t));
    const onScience = (science || []).some((t) => title.includes(t));
    if (kind === "Biography or history" || kind === "Editorial or guideline") return onTopic ? "C" : "";
    if (onTopic) return "A";
    if (onScience) return "B";   // the science the researcher asked about, studied without the Ayurvedic name
    return "";                   // not about this topic: left out, so it cannot pull the answer off topic
  }

  async function searchOnce(query) {
    const stop = new AbortController();
    const timer = window.setTimeout(() => stop.abort(), 30000);
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ data: [query, []], summary: "later" }),
        signal: stop.signal
      });
      return response.ok ? await response.json() : null;
    } catch {
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  }

  // Several searches for one topic (the topic itself, its trials, and for Panchakarma its procedures), merged, judged
  // for relevance and numbered by position: studies first, A then B then C, then verses.
  async function gatherResearch(title, firstPayload, terms, science) {
    // A topic with its own PubMed query (api/lanes.mjs) already gets its trials from it; asking twice at once hits PubMed's limit.
    const queries = mentor?.practices?.length ? [title] : firstPayload?.topic_words ? [`${title} clinical trial`] : [title, `${title} clinical trial`];
    if (science.length) queries.push(`${title} ${science.slice(0, 3).join(" ")}`, `${science.slice(0, 4).join(" ")} human study`);
    if (terms.includes("vamana")) queries.push("virechana basti clinical trial", "vamana nasya clinical study");
    const payloads = [firstPayload, ...(await Promise.all(queries.slice(0, 4).map(searchOnce)))].filter(Boolean);
    // The search also sends the topic's other names. A paper with a Sanskrit name in its title is on the topic; one with
    // only the modern name ("sciatica") is on the topic when it is an Ayurveda paper, and related science when it is not.
    const words = payloads.map((payload) => payload.topic_words).filter(Boolean);
    const own = title.toLowerCase();
    const same = words.filter((w) => (w.names || []).some((name) => own.includes(name)));
    const names = [...new Set([...terms, ...same.flatMap((w) => w.names || [])])];
    const modern = [...new Set(same.flatMap((w) => w.modern || []))].map((w) => w.toLowerCase());
    const studies = [];
    const background = [];
    const verses = [];
    const seenStudy = new Set();
    const seenVerse = new Set();
    let verseSummary = "";
    for (const payload of payloads) {
      const findings = Array.isArray(payload.findings) ? payload.findings : [];
      (Array.isArray(payload.sources) ? payload.sources : []).forEach((item, index) => {
        if (!item || typeof item !== "object") return;
        const key = String(item.title || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
        if (!key || seenStudy.has(key)) return;
        const heading = `${item.title || ""} ${item.journal || ""}`.toLowerCase();
        const ayurvedic = /ayurved|ayush/.test(heading) && modern.some((w) => heading.includes(w)) ? modern : [];
        const relevance = relevanceOf(item, [...names, ...ayurvedic], [...science, ...(mentor?.practices || []), ...modern]);
        if (!relevance) return;
        seenStudy.add(key);
        const original = Number.isInteger(item.number) ? item.number : index + 1;
        const abstract = findings.filter((f) => f && f.source === original && typeof f.text === "string").map((f) => f.text).join(" ").slice(0, 300);
        (relevance === "C" ? background : studies).push({ ...item, abstract, relevance });
      });
      (Array.isArray(payload.classical_refs) ? payload.classical_refs : []).forEach((item) => {
        if (!item || typeof item !== "object") return;
        const key = `${item.work}|${item.reference}`;
        if (seenVerse.has(key)) return;
        seenVerse.add(key);
        verses.push(item);
      });
      if (!verseSummary && payload.verse_summary) verseSummary = payload.verse_summary;
    }
    studies.sort((a, b) => (a.relevance === b.relevance ? 0 : a.relevance === "A" ? -1 : 1));
    return {
      // Only A and B are numbered and sent to AyurParam; background records are listed apart and never cited.
      sources: studies.slice(0, 6).map((item, index) => ({ ...item, number: index + 1 })),
      background: background.slice(0, 3),
      classical_refs: verses.slice(0, 6),
      findings: [],
      verse_summary: verseSummary
    };
  }

  // The project's name: the known topic ("Brahma muhurta") with the science asked about, or the first few words.
  function projectTitle(topic) {
    const text = fixSpelling(topic).toLowerCase();
    const words = text.match(/[\p{L}\p{M}]+/gu) || [];
    const key = Object.keys(TOPIC_FAMILY).find((k) => (k.includes(" ") ? text.includes(k) || text.includes(k.replace(" ", "")) : words.some((w) => namesTopic(w, k))));
    const science = scienceTerms(text).filter((t) => t.length > 3).slice(0, 2);
    // "amavata with its agni and srotas" is about the disease, not about agni.
    const disease = (text.match(DISEASES) || [])[0];
    if (disease && key && CONCEPTS.test(key)) return `${disease.charAt(0).toUpperCase()}${disease.slice(1)}`;
    if (key) return `${key.charAt(0).toUpperCase()}${key.slice(1)}${science.length ? ` and ${science.join(", ")}` : ""}`;
    const kept = words.filter((w) => w.length > 3 && !STOP.has(w) && !/^(investigat|evaluat|propos|provid|distinguish|recommend|explor|identif|res[ae]*r?ch|topi|gaps?$|unexplor|compar|please|give|tell|want|need|know|paper|link|citation|reference|some|latest)/.test(w)).slice(0, 6);
    const short = kept.join(" ");
    return short ? `${short.charAt(0).toUpperCase()}${short.slice(1)}` : String(topic).slice(0, 60);
  }

  function newProject(topic) {
    return {
      topic,
      title: projectTitle(topic),
      terms: topicTerms(projectTitle(topic).split(" and ")[0]),
      science: scienceTerms(topic),
      practices: Object.entries(TOPIC_PRACTICES).filter(([key]) => projectTitle(topic).toLowerCase().startsWith(key)).flatMap(([, list]) => list),
      research: { sources: [], classical_refs: [], findings: [] },
      texts: {},
      memory: { asked: [], explained: [], decisions: [], unresolved: [], next: "" },
      stages: { understanding: "Pending", literature: "Pending", gaps: "Pending", hypothesis: "Pending", methodology: "Pending", selection: "Pending" }
    };
  }

  // The research memory sent with every step: short, and only what the discussion has produced.
  function memoryText() {
    if (!mentor) return "";
    const m = mentor.memory;
    const studies = mentor.research.sources.map((s, i) => `[${i + 1}] ${s.title || "Study"}${s.year ? ` (${s.year})` : ""}: ${studyKindOf(s)}, ${{ A: "direct", B: "indirect", C: "background" }[s.relevance]}`).join("; ");
    const lines = [
      `Topic: ${mentor.title}`,
      `Stages: ${STAGES.map(([key, name]) => `${name} ${mentor.stages[key].toLowerCase()}`).join("; ")}`,
      studies ? `Papers found: ${studies}` : "Papers found: none",
      m.explained.length ? `Already explained: ${m.explained.join("; ")}` : "",
      mentor.texts.gaps ? `Gaps discussed: ${mentor.texts.gaps.slice(0, 450)}` : "",
      mentor.texts.topics ? `Topics proposed: ${mentor.texts.topics.slice(0, 500)}` : "",
      m.decisions.length ? `Decisions: ${m.decisions.join("; ")}` : "",
      m.asked.length ? `Questions asked: ${m.asked.slice(-4).join(" | ")}` : "",
      m.unresolved.length ? `Unresolved: ${m.unresolved.slice(0, 4).join("; ")}` : "",
      m.next ? `Next logical step: ${m.next}` : ""
    ];
    return lines.filter(Boolean).join("\n").slice(0, 1900);
  }

  function rememberFrom(step, text) {
    if (!mentor || !text) return;
    mentor.texts[step] = text;
    const m = mentor.memory;
    if (step === "concept") { m.explained.push(`classical concept of ${mentor.title}`); mentor.stages.understanding = "Completed"; }
    if (step === "gaps") {
      if (/^Gap 1:/m.test(text)) mentor.stages.gaps = "Proposed, to be verified";
      m.unresolved = (text.match(/(?:Not studied|Missing):[^\n]*/g) || []).map((x) => x.replace(/^(?:Not studied|Missing):\s*/, "").slice(0, 120)).slice(0, 3);
    }
    if (step === "connections") m.explained.push("classical, hypothesis and supported evidence kept apart");
    if (step === "topics") mentor.stages.hypothesis = "Proposed";
    if (step === "roadmap") mentor.stages.methodology = "Drafted";
    if (step === "verdict") {
      const word = (text.match(/^(NO-GO|GO|REVISE)/) || [])[1];
      if (word) { m.decisions.push(`Verdict on the best topic: ${word}`); mentor.stages.selection = word === "GO" ? "Completed: GO" : `Decided: ${word}`; }
    }
    if (step === "explain") m.explained.push("a simpler explanation was asked for");
    const next = (text.match(/Next step:\s*([^\n]+)/) || [])[1];
    if (next) m.next = next.slice(0, 200);
  }

  // The next logical step, said without being asked, and the buttons that take it.
  function proactiveNext() {
    const s = mentor.stages;
    if (s.methodology === "Pending" && s.hypothesis !== "Pending") {
      return { text: "Next step: pick the strongest of the three topics and turn it into a roadmap, so its feasibility can be tested before you commit.", step: "roadmap", label: "Build the roadmap (Step 6)" };
    }
    if (s.selection === "Pending" && s.methodology !== "Pending") {
      return { text: "Next step: test this topic critically for novelty, evidence and feasibility before you commit to it.", step: "verdict", label: "GO, REVISE or NO-GO (Step 7)" };
    }
    if (s.selection.startsWith("Decided")) {
      return { text: "Next step: tighten the research question where the verdict found weaknesses, then check PubMed, CTRI and ClinicalTrials.gov for trials this search missed.", step: "answer", label: "How do I tighten the question?" };
    }
    return { text: "Next step: verify the gaps against PubMed, CTRI and ClinicalTrials.gov, because one search can miss trials.", step: "answer", label: "Which trials should I check first?" };
  }

  async function fetchMentorStep(step, research, extra) {
    for (let attempt = 1; attempt <= 2; attempt += 1) {
      const started = Date.now();
      const stop = new AbortController();
      const timer = window.setTimeout(() => stop.abort(), 58000);
      try {
        const response = await fetch("/api/mentor", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ topic: mentor.title, step, research: { sources: research.sources, classical_refs: research.classical_refs },
            memory: memoryText(), context: (extra && extra.context) || "", question: ((extra && extra.question) || mentor.topic).slice(0, 600) }),
          signal: stop.signal
        });
        const reply = response.ok ? await response.json() : null;
        if (reply && reply.model_status === "working" && reply.text) return reply.text;
        if (reply && reply.model_status === "off") return "";
      } catch (error) {
        console.warn("AyurParam mentor step failed", step, error);
      } finally {
        window.clearTimeout(timer);
      }
      if (attempt === 1 && Date.now() - started < 20000) await new Promise((resolve) => window.setTimeout(resolve, 4000));
      else break;
    }
    return "";
  }

  function mentorBubble(title) {
    const message = document.createElement("article");
    message.className = "drawer-message drawer-message--assistant";
    message.append(createAssistantAvatar());
    const bubble = document.createElement("div");
    bubble.className = "drawer-answer drawer-mentor";
    const head = document.createElement("p");
    head.className = "drawer-mentor-title";
    head.textContent = title;
    bubble.append(head);
    message.append(bubble);
    chatThread.append(message);
    scrollChatToEnd();
    return bubble;
  }

  function mentorSection(bubble, heading) {
    const h = document.createElement("p");
    h.className = "drawer-ref-head";
    h.textContent = heading;
    bubble.append(h);
    const body = document.createElement("div");
    bubble.append(body);
    return body;
  }

  function lead(body, text) {
    const p = document.createElement("p");
    p.className = "drawer-ref-lead";
    p.textContent = text;
    body.append(p);
    return p;
  }

  function waitingDots(body) {
    const wait = document.createElement("div");
    wait.className = "drawer-wait";
    const status = document.createElement("span");
    status.className = "drawer-status";
    status.textContent = "Reading the sources and writing…";
    const dots = document.createElement("span");
    dots.className = "drawer-typing-dots";
    dots.setAttribute("aria-hidden", "true");
    dots.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));
    wait.append(status, dots);
    body.append(wait);
    followWriting();
    return wait;
  }

  // Text with [n] links. A study number opens its own page; a verse number opens the verse where it is listed.
  function citedParagraph(text, research, verseItems) {
    const p = document.createElement("p");
    const studies = research.sources || [];
    const verses = research.classical_refs || [];
    const total = studies.length + verses.length;
    String(text).split(/(\[\d+\])/).forEach((part) => {
      const cite = part.match(/^\[(\d+)\]$/);
      if (!cite) { if (part) p.append(document.createTextNode(part)); return; }
      const n = Number(cite[1]);
      if (n < 1 || n > total) return;
      if (n <= studies.length) {
        const item = studies[n - 1];
        const href = studyLink(item);
        p.append(href ? anchorTo(href, `[${n}]`, [item.title, item.year].filter(Boolean).join(", ")) : document.createTextNode(`[${n}]`));
      } else {
        const index = n - studies.length - 1;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "drawer-cite";
        button.textContent = `[${n}]`;
        button.title = [verses[index].work, verses[index].reference].filter(Boolean).join(", ");
        button.addEventListener("click", () => {
          const target = verseItems[index];
          if (target) { target.open = true; target.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
        });
        p.append(button);
      }
    });
    return p;
  }

  function verseList(body, research, offset) {
    const items = [];
    (research.classical_refs || []).forEach((item, index) => {
      const details = document.createElement("details");
      details.className = "drawer-ref";
      const summary = document.createElement("summary");
      summary.textContent = `[${offset + index + 1}] ${verseReference(item)}`;
      details.append(summary);
      if (item.text) {
        const verse = document.createElement("p");
        verse.className = "drawer-verse";
        verse.lang = "sa";
        verse.textContent = item.text;
        details.append(verse);
      }
      const edition = httpsOnly(item.url);
      if (edition) details.append(anchorTo(edition, item.chapter ? "Read the chapter" : "Open the source edition"));
      body.append(details);
      items[index] = details;
    });
    return items;
  }

  function studyList(body, studies) {
    const groups = [["A", "A. Directly relevant"], ["B", "B. Indirectly relevant (a related practice or science)"]];
    groups.forEach(([key, name]) => {
      const group = studies.map((item, index) => ({ item, index })).filter(({ item }) => item.relevance === key);
      if (!group.length) return;
      const h = document.createElement("p");
      h.className = "drawer-group";
      h.textContent = name;
      body.append(h);
      const list = document.createElement("ul");
      list.className = "drawer-ref-list";
      group.forEach(({ item, index }) => {
        const li = document.createElement("li");
        const label = `[${index + 1}] ${studyReference(item)}`;
        const href = studyLink(item);
        li.append(href ? anchorTo(href, label) : document.createTextNode(label));
        const kind = document.createElement("span");
        kind.className = "drawer-kind";
        kind.textContent = ` · ${studyKindOf(item)}`;
        li.append(kind);
        list.append(li);
      });
      body.append(list);
    });
  }

  // What each kind of study can and cannot show. It follows from the kind alone, so it needs no model and invents nothing.
  const KIND_LIMIT = {
    "Randomised trial": "Can test an effect; check its size and how long it ran",
    "Clinical study": "Tests an effect, but without a randomised trial the cause stays uncertain",
    Survey: "Shows what people know or do; does not test any effect",
    "Case report": "One patient; cannot show that the treatment worked",
    Review: "Sums up earlier work; adds no new data",
    "Systematic review": "Sums up trials; only as strong as the trials in it",
    "Protocol (no results yet)": "A plan; no results yet",
    "Laboratory study": "Animals or cells; not yet people",
    Study: "Read the paper: its design is not named in the title"
  };

  function compareStudies(body, title, studies) {
    const table = document.createElement("table");
    table.className = "drawer-compare";
    const head = document.createElement("tr");
    ["Paper", "Kind", "What it leaves open"].forEach((name) => {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = name;
      head.append(th);
    });
    table.append(head);
    studies.forEach((item, index) => {
      const kind = studyKindOf(item);
      const row = document.createElement("tr");
      const paper = document.createElement("td");
      const href = studyLink(item);
      const label = `[${index + 1}]${item.year ? ` ${item.year}` : ""}`;
      paper.append(href ? anchorTo(href, label, item.title || "") : document.createTextNode(label));
      const kindCell = document.createElement("td");
      kindCell.textContent = kind.replace(" (no results yet)", "");
      const open = document.createElement("td");
      open.textContent = KIND_LIMIT[kind] || KIND_LIMIT.Study;
      row.append(paper, kindCell, open);
      table.append(row);
    });
    body.append(table);
    const kinds = studies.map(studyKindOf);
    const direct = studies.filter((item) => item.relevance === "A");
    const missing = [];
    if (!direct.length) missing.push(`No paper found studies ${title} as a whole; they cover only parts of it.`);
    else if (direct.every((item) => !/trial|Clinical/i.test(studyKindOf(item)))) missing.push(`${direct.length === 1 ? "The one paper" : `The ${direct.length} papers`} directly on ${title} ${direct.length === 1 ? "does" : "do"} not test ${topicKind(title) === "disease" ? "a treatment" : topicKind(title) === "concept" ? "it in a clinical study" : "its effect on health"}.`);
    if (!kinds.includes("Randomised trial")) missing.push("No randomised trial is among the papers found.");
    if (missing.length) {
      const list = document.createElement("ul");
      list.className = "drawer-ref-list";
      missing.forEach((words) => { const li = document.createElement("li"); li.textContent = words; list.append(li); });
      lead(body, "What these papers have not done:");
      body.append(list);
    }
  }

  // Steps 3 and 5 are built from the records found: the kind of each paper and whether it is on the topic itself. Every
  // reader gets them complete, at once, and each line points to the papers it rests on.
  function builtStep(step) {
    const t = mentor.title;
    const studies = mentor.research.sources.map((item, index) => ({ kind: studyKindOf(item), relevance: item.relevance, cite: `[${index + 1}]` }));
    const cites = (list) => list.map((item) => item.cite).join("");
    const direct = studies.filter((item) => item.relevance === "A");
    const parts = studies.filter((item) => item.relevance === "B");
    const tests = (item) => /Randomised|Clinical/.test(item.kind);
    const trials = studies.filter((item) => item.kind === "Randomised trial");
    const surveys = studies.filter((item) => item.kind === "Survey");
    const reviews = studies.filter((item) => /eview/.test(item.kind));
    const small = studies.filter((item) => /Clinical|Case report/.test(item.kind));
    const routine = mentor.practices.length > 0;
    const about = topicKind(t);
    if (step === "gaps") {
      const gaps = [];
      if (!studies.length) return `A gap can be named only after the papers are compared, and this search found none on ${t}.\nSearch next: PubMed ("${t}" with Ayurveda), AYUSH Research Portal, DHARA and CTRI.\nThen write down for each paper: who was studied, what was given, what was measured. What no paper covers is your gap.`;
      if (!direct.length) gaps.push(`No paper on ${t} itself was found.\nFound: ${parts.length ? `papers on related practices or science only ${cites(parts)}.` : "no paper in this search."}\nMissing: a study that looks at ${t} directly.`);
      else if (!direct.some(tests) && about === "disease") gaps.push(`How well a treatment of ${t} works is not tested in the papers found.\nFound: papers that describe or review the topic ${cites(direct)}.\nMissing: symptoms and daily function measured before and after treatment, in patients diagnosed by written criteria.`);
      else if (!direct.some(tests) && about === "concept") gaps.push(`The papers found on ${t} include no clinical study.\nFound: papers that describe or review the topic ${cites(direct)}.\nMissing: a tested way to measure ${t} in people, used in a clinical study.`);
      else if (!direct.some(tests)) gaps.push(`The effect of ${t} on health is not tested in the papers found.\nFound: ${surveys.length ? `what people know and do ${cites(surveys)}` : `papers that describe the topic ${cites(direct)}`}.\nMissing: a measured health result in people who follow or receive it.`);
      if (routine && parts.length) gaps.push(`These papers study single practices, not the whole routine.\nFound: papers on one practice at a time ${cites(parts)}.\nMissing: whether the full routine does more than one practice alone.`);
      if (!trials.length) gaps.push(`No randomised trial was found.\nFound: ${studies.length ? `${[small.length && `small studies or case reports ${cites(small)}`, reviews.length && `reviews ${cites(reviews)}`].filter(Boolean).join(" and ") || `other kinds of papers ${cites(studies)}`}.` : "no paper in this search."}\nMissing: a trial with a comparison group chosen at random.`);
      else gaps.push(`Trials exist ${cites(trials)}, and need to be repeated.\nMissing: a second trial in another place, with more people and a longer follow-up.`);
      if (gaps.length < 3) gaps.push(`Constitution (prakriti) is not named in the titles found.\nMissing: whether the result differs between vata, pitta and kapha prakriti, judged with a tested questionnaire.`);
      return gaps.slice(0, 3).map((words, index) => `Gap ${index + 1}: ${words}`).join("\n\n");
    }
    if (step !== "topics") return "";
    const base = (list) => (list.length ? `\nBuilds on: ${cites(list)}` : "");
    const topics = routine ? [
      `Effect of ${t} on sleep and stress\nQuestion: Do healthy adults who follow ${t} for 12 weeks sleep better and feel less stress than those who keep their usual routine?\nMeasure: sleep and stress questionnaires, and a wearable sleep tracker.\nDesign: randomised controlled trial.\nChallenge: people may not follow the routine every day, so record it daily.${base(small.length ? small : direct)}`,
      `Full routine or one practice\nQuestion: Does the full ${t} do more than a single practice such as oil massage?\nMeasure: the same scores in all groups at the start, 6 and 12 weeks.\nDesign: trial with three groups: full routine, one practice, usual routine.\nChallenge: it needs more people than a trial with two groups.${base(parts.slice(0, 3))}`,
      `Who follows ${t}, and what stops them\nQuestion: Which practices do working adults follow, and what are the main barriers?\nMeasure: a questionnaire tested first on a small group.\nDesign: survey in towns and villages.\nChallenge: people may report more than they really do.${base(surveys)}`
    ] : [
      `What is already known on ${t}\nQuestion: What has been tested on ${t}, and how strong is that evidence?\nMeasure: results and quality of every study found.\nDesign: systematic review, registered before it starts.\nChallenge: many Ayurveda papers are outside PubMed, so search AYUSH Research Portal and CTRI too.${base(reviews.length ? reviews : studies.slice(0, 3))}`,
      `A reliable way to assess ${t}\nQuestion: Do two Ayurveda physicians assess ${t} in the same way?\nMeasure: how often they agree, using one written form.\nDesign: agreement study.\nChallenge: the form must follow the classical description and stay short.${base(direct.slice(0, 3))}`,
      trials.length ? `A stronger trial on ${t}\nQuestion: Does the best result among the trials found ${cites(trials)} hold in a second trial in another place?\nMeasure: the same main score as in the earlier trial, with a longer follow-up.\nDesign: randomised controlled trial, with the number of people calculated from the earlier result.\nChallenge: use the same treatment and the same diagnosis rules, or the two trials cannot be compared.${base(trials)}`
      : `${about === "disease" ? `A pilot trial of one treatment for ${t}` : `A pilot trial on ${t}`}\nQuestion: Can a controlled study ${about === "disease" ? "of one classical treatment for" : "on"} ${t} be run safely, with enough people staying to the end?\nMeasure: how many join, stay and complete, with one main health score.\nDesign: pilot randomised trial with ethics approval and a qualified physician.\nChallenge: a pilot shows whether a trial can be done, not yet whether it works.${base(small.length ? small : trials)}`
    ];
    return topics.map((words, index) => `Topic ${index + 1}: ${words}`).join("\n\n");
  }

  // The research journey: every stage on its own full-width row, name first, state under it. Shown again only when a
  // stage has moved, not under every answer.
  let journeyShown = "";
  function journeyTable(bubble) {
    const now = `${mentor.title}|${JSON.stringify(mentor.stages)}`;
    if (now === journeyShown) return;
    journeyShown = now;
    const card = document.createElement("section");
    card.className = "drawer-journey";
    const done = STAGES.filter(([key]) => mentor.stages[key] !== "Pending").length;
    const head = document.createElement("p");
    head.className = "drawer-journey-head";
    head.textContent = `Your research journey: ${done} of ${STAGES.length} stages started`;
    const list = document.createElement("ol");
    STAGES.forEach(([key, name], index) => {
      const state = mentor.stages[key];
      const row = document.createElement("li");
      row.dataset.state = state === "Pending" ? "pending" : /^Completed/.test(state) ? "done" : "active";
      const number = document.createElement("span");
      number.className = "drawer-journey-number";
      number.setAttribute("aria-hidden", "true");
      number.textContent = String(index + 1);
      const words = document.createElement("div");
      const title = document.createElement("b");
      title.textContent = name;
      const status = document.createElement("span");
      status.textContent = state === "Pending" ? "Not started yet" : state;
      words.append(title, status);
      row.append(number, words);
      list.append(row);
    });
    card.append(head, list);
    bubble.append(card);
    followWriting();
  }

  let mentorWriting = Promise.resolve();   // the text being written out now
  async function modelStep(bubble, heading, step, research, verseItems, extra) {
    const ready = builtStep(step);
    const asked = ready ? Promise.resolve(ready) : fetchMentorStep(step, research, extra);   // the next step is asked for while the last one is being written out
    await mentorWriting;
    const body = mentorSection(bubble, heading);
    const dots = waitingDots(body);
    let text = await asked;
    if (!text && step === "connections") {
      text = `${verseItems?.length ? "A. Classical: see the verses listed in Step 1." : "A. Classical: no classical verse was found for this topic."}\nB. Hypothesis: ${mentor.title} may be linked to a process that can be measured in the body, such as inflammation, digestion or sleep. This is only an idea: choose one marker and test it.\nC. Supported: ${research.sources.length ? "check the idea against the papers in Step 2." : "no paper was found in this search."}`;
    }
    dots.remove();
    if (text) {
      const p = citedParagraph(text, research, verseItems);
      body.append(p);
      mentorWriting = writeOut(p);
    } else lead(body, "This step did not finish. Please ask for it again below.");
    rememberFrom(step, text);
    scrollChatToEnd();
    return text;
  }

  async function offerNext(bubble) {
    await mentorWriting;
    const next = proactiveNext();
    mentor.memory.next = next.text.replace(/^Next step:\s*/, "");
    const nextLine = lead(bubble, next.text);
    nextLine.classList.add("drawer-next");
    await writeOut(nextLine);
    journeyTable(bubble);
    const actions = [{ label: next.label, run: () => (next.step === "answer" ? runMentorFollowUp(next.label) : runMentorStep(next.step)) }];
    if (next.step !== "verdict" && mentor.stages.selection === "Pending") actions.push({ label: "GO, REVISE or NO-GO (Step 7)", run: () => runMentorStep("verdict") });
    actions.push({ label: "Explain the last step more simply", run: () => runMentorStep("explain") });
    showSuggestions(actions.slice(0, 3));
  }

  async function runMentorReview(topic, payload) {
    mentor = newProject(topic);
    const bubble = mentorBubble(`Research mentor: ${mentor.title}`);
    const searching = lead(bubble, "Searching the classical texts and modern studies…");
    mentor.research = await gatherResearch(mentor.title, payload, mentor.terms, mentor.science);
    mentor.stages.literature = "In progress";
    searching.remove();
    const research = mentor.research;
    const studies = research.sources;

    const step1 = mentorSection(bubble, "Step 1: The Ayurvedic concept");
    let verseItems = [];
    if (research.classical_refs.length) {
      const versesOnly = research.classical_refs.filter((item) => !item.chapter).length;
      if (research.verse_summary) lead(step1, research.verse_summary.replace(/^The \d+ classical verses?\b/, `The ${versesOnly} classical verse${versesOnly === 1 ? "" : "s"}`));
      else if (!versesOnly) lead(step1, "This disease has its own chapter in the classical text on diagnosis:");
      verseItems = verseList(step1, research, studies.length);
    } else {
      lead(step1, "Our search found no classical verse for this topic, so no classical reference is given.");
    }
    if (mentor.terms.includes("vamana")) lead(step1, "Vamana, virechana, basti and nasya are clinical procedures done under a qualified Ayurveda physician; nothing here is a guide to doing them at home.");
    const dots1 = waitingDots(step1);
    const concept = await fetchMentorStep("concept", research);
    dots1.remove();
    rememberFrom("concept", concept);
    if (concept) {
      const p = citedParagraph(concept, research, verseItems);
      step1.append(p);
      await writeOut(p);
    }

    const step2 = mentorSection(bubble, "Step 2: Existing research found");
    if (studies.length) studyList(step2, studies);
    if ((research.background || []).length) {
      const h = document.createElement("p");
      h.className = "drawer-group";
      h.textContent = "C. Background only (not evidence, not cited)";
      step2.append(h);
      const list = document.createElement("ul");
      list.className = "drawer-ref-list";
      research.background.forEach((item) => {
        const li = document.createElement("li");
        const label = `${item.title || "Record"}${item.year ? ` (${item.year})` : ""}`;
        const href = studyLink(item);
        li.append(href ? anchorTo(href, label) : document.createTextNode(label));
        const kind = document.createElement("span");
        kind.className = "drawer-kind";
        kind.textContent = ` · ${studyKindOf(item)}`;
        li.append(kind);
        list.append(li);
      });
      step2.append(list);
    }
    const evidence = studies.length;
    lead(step2, evidence <= 2
      ? `Our searches found ${evidence === 0 ? "no study" : evidence === 1 ? "only 1 study" : "only 2 studies"} that can count as evidence. That does not prove the topic is unexplored; check PubMed, CTRI and ClinicalTrials.gov before deciding.`
      : `These ${studies.length} records come from several searches, not the whole literature.`);
    mentor.stages.literature = "First pass done";
    const missing = { classical: !research.classical_refs.length, modern: evidence <= 2 };
    if (missing.classical || missing.modern) lookNext(step2, mentor.title, missing);

    if (studies.length) {
      const compared = mentorSection(bubble, "The papers side by side");
      compareStudies(compared, mentor.title, studies);
      await writeOut(...compared.children);
    }

    await modelStep(bubble, "Step 3: Research gaps", "gaps", research, verseItems, {});
    await modelStep(bubble, "Step 4: Links to modern science (A classical, B hypothesis, C supported)", "connections", research, verseItems);
    await modelStep(bubble, "Step 5: Three PhD-level topics", "topics", research, verseItems, {});
    await offerNext(bubble);
  }

  const STEP_HEADINGS = { roadmap: "Step 6: Research roadmap", verdict: "Step 7: Is it worth pursuing?", explain: "Step 8: Explained more simply", topics: "Step 5: Three PhD-level topics", gaps: "Step 3: Research gaps" };

  async function runMentorStep(step) {
    if (!mentor) return;
    const last = mentor.texts[step === "explain" ? (mentor.lastStep || "gaps") : step === "verdict" ? "roadmap" : "topics"] || mentor.texts.topics || mentor.texts.gaps || "";
    const bubble = mentorBubble("Research mentor");
    const text = await modelStep(bubble, STEP_HEADINGS[step] || "Next step", step, mentor.research, [], { context: last.slice(0, 2500) });
    if (text && step !== "explain") mentor.lastStep = step;
    await offerNext(bubble);
  }

  // "Give me the paper links / citations / key points": answered from the records already found, without the model.
  function wantsReferences(question) {
    const q = String(question);
    return /\b(links?|citations?|references?|doi|pmid|key ?points?)\b/i.test(q)
      || /\b(give|provide|send|show|list|share)\b.*\b(papers?|sources?|studies)\b|\b(papers?|sources?|studies)\b.*\b(dijiye|chahiye|bhejo|dikhao|do\s*$)/i.test(q);
  }

  async function showReferences() {
    const bubble = mentorBubble("Research mentor");
    if (!mentor.research.sources.length && !mentor.research.classical_refs.length) {
      const searching = lead(bubble, "Searching the classical texts and modern studies…");
      mentor.research = await gatherResearch(mentor.title, null, mentor.terms, mentor.science);
      searching.remove();
    }
    const { sources, classical_refs: verses } = mentor.research;
    const papers = mentorSection(bubble, "Research papers and links");
    if (sources.length) studyList(papers, sources);
    else lead(papers, "Our search found no study for this topic. That does not prove none exists; check PubMed and CTRI.");
    const points = sources.map((s, i) => ({ n: i + 1, text: String(s.abstract || "").trim() })).filter((x) => x.text);
    if (points.length) {
      const body = mentorSection(bubble, "Key points (from each paper's abstract)");
      points.forEach(({ n, text }) => {
        const whole = text.slice(0, text.search(/[.!?][^.!?]*$/) + 1);   // no sentence cut in the middle
        body.append(citedParagraph(`${whole || `${text}…`} [${n}]`, mentor.research, []));
      });
    }
    if (verses.length) verseList(mentorSection(bubble, "Classical references"), mentor.research, sources.length);
    await offerNext(bubble);
  }

  // A question in an open project: answered as a supervisor would, with the memory and a fresh search for the question.
  async function runMentorFollowUp(question) {
    mentor.memory.asked.push(question.slice(0, 160));
    if (wantsReferences(question)) { await showReferences(); return; }
    if (/did ?n.?t understand|not clear|samajh|samjha|simpl/i.test(question)) { await runMentorStep("explain"); return; }
    if (/\b(go|no-go|revise|worth pursuing|evaluate)\b/i.test(question)) { await runMentorStep("verdict"); return; }
    if (/\broadmap\b|how (do|should) i (do|conduct|plan)/i.test(question)) { await runMentorStep("roadmap"); return; }
    const bubble = mentorBubble("Research mentor");
    const searching = lead(bubble, "Checking the sources for this question…");
    const science = [...new Set([...mentor.science, ...scienceTerms(question)])];
    const fresh = await gatherResearch(mentor.title, await searchOnce(`${mentor.title} ${question}`.slice(0, 300)), mentor.terms, science);
    searching.remove();
    // New studies join the project's list (old numbers stay the same; new ones come after).
    const known = new Set(mentor.research.sources.map((s) => String(s.title || "").toLowerCase()));
    const added = fresh.sources.filter((s) => !known.has(String(s.title || "").toLowerCase()));
    const sources = [...mentor.research.sources, ...added].slice(0, 10).map((s, i) => ({ ...s, number: i + 1 }));
    const verses = mentor.research.classical_refs.length ? mentor.research.classical_refs : fresh.classical_refs;
    mentor.research = { ...mentor.research, sources, classical_refs: verses };
    const body = mentorSection(bubble, "Answer");
    const dots = waitingDots(body);
    const text = await fetchMentorStep("answer", mentor.research, { question });
    dots.remove();
    if (text) {
      const p = citedParagraph(text, mentor.research, []);
      body.append(p);
      await writeOut(p);
    } else {
      lead(body, "I do not have a direct source for this question yet. Start from the papers and verses already listed for this topic, and use these searches for the rest.");
      lookNext(body, projectTitle(question));
    }
    rememberFrom("answer", text);
    if (added.length) {
      const more = mentorSection(bubble, "New studies found for this question");
      studyList(more, sources.slice(sources.length - added.length).map((s) => s));
    }
    await offerNext(bubble);
  }

  function wantsMentor(question) {
    if (mentor && NEW_TOPIC.test(question.trim())) return "review";
    if (mentor) return "follow-up";
    if (RESEARCH_WORDS.test(question)) return "review";
    // "only Ayurveda …", "explain deeply …": the reader wants an answer, not a research review.
    const sides = wantedSides(question);
    if (!sides.ayurveda || !sides.modern || DEPTH.test(question)) return "";
    const words = question.trim().split(/\s+/).length;
    if (askedForTopic && words <= 6 && !QUICK_START.test(question.trim())) return "review";
    return "";
  }


  // The chat can be dragged wider or narrower by its left edge on a computer; the width is kept on this device.
  (function setUpChatResize() {
    const drawer = document.getElementById("chatDrawer");
    const handle = document.getElementById("chatResizeHandle");
    if (!drawer || !handle) return;
    const KEY = "anvesha_chat_width";
    const wide = () => window.innerWidth > 760;
    const clamp = (px) => Math.round(Math.min(Math.max(px, 360), window.innerWidth * 0.7));
    const apply = (px) => { if (wide() && px) drawer.style.width = `${clamp(px)}px`; else drawer.style.width = ""; };
    let saved = 0;
    try { saved = Number(localStorage.getItem(KEY)) || 0; } catch { saved = 0; }
    apply(saved);
    window.addEventListener("resize", () => apply(saved));
    const save = () => { try { localStorage.setItem(KEY, String(saved)); } catch { /* private mode */ } };
    handle.addEventListener("pointerdown", (event) => {
      if (!wide()) return;
      event.preventDefault();
      handle.setPointerCapture?.(event.pointerId);
      document.body.classList.add("chat-resizing");
      const move = (e) => { saved = clamp(window.innerWidth - e.clientX); apply(saved); };
      const stop = () => {
        document.body.classList.remove("chat-resizing");
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", stop);
        handle.removeEventListener("pointercancel", stop);
        save();
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", stop);
      handle.addEventListener("pointercancel", stop);
    });
    handle.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      saved = clamp((saved || drawer.getBoundingClientRect().width) + (event.key === "ArrowLeft" ? 40 : -40));
      apply(saved);
      save();
    });
  })();

  // What the search really found, said while AyurParam writes, so the reader is not left with moving dots alone.
  function foundLine(payload) {
    const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
    const verses = (payload?.classical_refs || []).length;
    const studies = (payload?.sources || []).length;
    if (!verses && !studies) return "No source found for this. Writing from general knowledge…";
    return `Found ${[verses && count(verses, "classical verse", "classical verses"), studies && count(studies, "study", "studies")].filter(Boolean).join(" and ")}. Reading and writing…`;
  }

  function appendTypingIndicator() {
    const message = document.createElement("article");
    message.className = "drawer-message drawer-message--assistant";
    message.setAttribute("aria-label", "AyurParam is responding");
    message.append(createAssistantAvatar());

    const bubble = document.createElement("div");
    const dots = document.createElement("span");
    dots.className = "drawer-typing-dots";
    dots.setAttribute("aria-hidden", "true");
    dots.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));
    const status = document.createElement("span");
    status.className = "drawer-status";
    status.textContent = "Searching the classical texts and modern studies…";
    bubble.append(status, dots);
    message.append(bubble);
    chatThread.append(message);
    message.say = (words) => { status.textContent = words; followWriting(); };
    // The answer as it is written. It is NOT a checked answer, and the note above it says so: the check may drop
    // sentences it cannot support, and PR-27's reader takes out any reference the search did not retrieve. Whatever
    // is shown here is replaced by the checked answer when the check has run.
    let draft;
    message.writing = (text) => {
      if (!draft) {
        const note = document.createElement("p");
        note.className = "drawer-writing-note";
        note.textContent = WRITING_NOTE;
        draft = document.createElement("p");
        draft.className = "drawer-writing";
        bubble.append(note, draft);
        status.textContent = "AyurParam is writing…";
      }
      draft.textContent = text;
      followWriting();
    };
    message.checking = () => {
      status.textContent = "Checking what it wrote against the verses and studies…";
      followWriting();
    };
    // A Stop while it is being written. Stopping leaves no checked answer, so the page falls back to the retrieved
    // verses and studies and says why.
    message.stoppable = (cancel) => {
      if (message.querySelector(".drawer-stop")) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "drawer-stop";
      button.textContent = "Stop";
      button.addEventListener("click", () => { button.disabled = true; button.textContent = "Stopping…"; cancel(); });
      bubble.append(button);
    };
    scrollChatToEnd();
    return message;
  }

  // Patient details are taken in the separate form, never here. What this chat once saved in the browser is cleared.
  try { window.localStorage.removeItem("anvesha_profile"); } catch { /* storage is off */ }

  // Questions the server suggests when nothing was found: shown as buttons under the answer.
  // Takes the chips away. showSuggestions returns early on an empty list, so it cannot be used to clear them.
  function clearSuggestions() {
    if (drawerSuggestions) drawerSuggestions.textContent = "";
  }

  function showSuggestions(list) {
    if (!drawerSuggestions || !Array.isArray(list) || !list.length) return;
    drawerSuggestions.textContent = "";
    list.slice(0, 3).forEach((prompt) => {
      // A research-mentor button runs its step directly; a question is asked as if typed.
      if (prompt && typeof prompt === "object" && typeof prompt.run === "function") {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = prompt.label;
        button.addEventListener("click", () => runAction(prompt.label, prompt.run));
        drawerSuggestions.append(button);
        return;
      }
      // A key-term chip: its label says what it is about, and a tap asks the full question.
      if (prompt && typeof prompt === "object" && typeof prompt.ask === "string") {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = prompt.label;
        button.addEventListener("click", () => submitChatQuestion(prompt.ask));
        drawerSuggestions.append(button);
        return;
      }
      if (typeof prompt !== "string" || !prompt.trim()) return;
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = prompt;
      button.addEventListener("click", () => submitChatQuestion(prompt));
      drawerSuggestions.append(button);
    });
    drawerSuggestions.hidden = false;
  }

  async function runAction(label, run) {
    if (chatPending) return;
    chatPending = true;
    drawerSendButton.disabled = true;
    drawerChatInput.disabled = true;
    drawerSuggestions.hidden = true;
    appendChatMessage(label, "user");
    try { await run(); }
    catch (error) { console.error("AyurParam mentor action failed", error); }
    finally {
      chatPending = false;
      drawerSendButton.disabled = false;
      drawerChatInput.disabled = false;
      drawerChatInput.focus();
    }
  }

  async function fetchChat(question) {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ data: [question, []], summary: "later" })
    });

    const responseText = await response.text();
    let payload;
    try {
      payload = JSON.parse(responseText);
    } catch {
      throw new Error(`Unexpected response (${response.status})`);
    }

    if (!response.ok) {
      throw new Error(payload.error || `Request failed (${response.status})`);
    }
    return payload;
  }

  async function getChatAnswer(question) {
    const payload = await fetchChat(question);
    window.__lastResearch = payload;
    // Question ideas only where they help: after a greeting or when nothing was found (not under every answer).
    const foundSomething = (payload.sources || []).length || (payload.classical_refs || []).length;
    // While AyurParam is still writing, no ideas yet: they come only if no answer and nothing found.
    if (payload.mode === "greeting" || (!foundSomething && !payload.summary_pending)) window.setTimeout(() => showSuggestions(payload.suggestions), 0);
    const text = formatChatPayload(payload);
    if (!text.trim()) {
      throw new Error(payload.error || "No evidence was found for this question.");
    }
    return text;
  }


  // AyurParam writes the answer in a second request, so the model has a whole request's time. Asked once more after a
  // short wait if it was busy (a cold start). Resolves to the reply, or null when there is no usable answer.
  // Reads the answer as the server writes it: one JSON object per server-sent event. "writing" carries the text so far
  // (not checked), "checking" says the check has started, "done" carries the reply the page keeps. A server that does
  // not stream answers with plain JSON instead, and this is never reached.
  async function readStream(response, hooks) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let done = null;
    for (;;) {
      const { value, done: finished } = await reader.read();
      if (finished) break;
      buffer += decoder.decode(value, { stream: true });
      let at;
      while ((at = buffer.indexOf("\n\n")) !== -1) {
        const frame = buffer.slice(0, at);
        buffer = buffer.slice(at + 2);
        const name = (frame.match(/^event: (.*)$/m) || [])[1];
        const line = (frame.match(/^data: (.*)$/m) || [])[1];
        if (!line) continue;
        let data;
        try { data = JSON.parse(line); } catch { continue; }
        if (name === "writing" && typeof data.text === "string") hooks.onWriting?.(data.text);
        else if (name === "checking") hooks.onChecking?.();
        else if (name === "done") done = data;
      }
    }
    return done;
  }

  async function fetchSummary(question, payload, hooks = {}) {
    const research = { sources: payload.sources || [], findings: payload.findings || [], classical_refs: payload.classical_refs || [] };
    let stopped = false;
    for (let attempt = 1; attempt <= 2; attempt += 1) {
      const started = Date.now();
      const stop = new AbortController();
      const timer = window.setTimeout(() => stop.abort(), 58000);
      // The reader can stop it while it is being written; a stop is not retried.
      hooks.onStoppable?.(() => { stopped = true; stop.abort(); });
      try {
        const response = await fetch("/api/summary", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question, research, stream: hooks.onWriting ? true : undefined }),
          signal: stop.signal
        });
        const streamed = response.ok && /text\/event-stream/i.test(response.headers.get("content-type") || "");
        const reply = response.ok ? (streamed ? await readStream(response, hooks) : await response.json()) : null;
        if (reply && (reply.model_status === "working" || (reply.model_status === "unchecked" && reply.model_text))) return reply;
        if (reply && reply.model_status === "off") return null;
      } catch (error) {
        if (stopped) return { model_status: "stopped" };
        console.warn("AyurParam summary request failed", error);
      } finally {
        window.clearTimeout(timer);
      }
      if (stopped) return { model_status: "stopped" };
      // Asked once more only after a quick failure (a model that was just starting); a long wait is not repeated.
      if (attempt === 1 && Date.now() - started < 20000) await new Promise((resolve) => window.setTimeout(resolve, 5000));
      else break;
    }
    return null;
  }

  // The research payload with AyurParam's answer added (or marked as not available).
  function withSummary(payload, reply) {
    if (!reply) return { ...payload, summary_pending: false, model_status: "not_working" };
    return { ...payload, ...reply, summary_pending: false };
  }


  // The AyurParam answer for the chat panel, in plain words; "" when there is none.
  function summaryText(reply) {
    if (!reply) return "";
    // The chat's own footer already says it is not for medical decisions, so no disclaimer line per answer. Source numbers
    // like [1] stay: the chat turns them into links to the same verse or study listed under the answer.
    const clean = (t) => String(t || "").replace(/\s*Not medical advice\.?/gi, "").replace(/\s*General background[^.]*\.?/gi, "").trim();
    if (reply.model_status === "stopped") return "";          // stopped before the check: nothing written is shown
    if (reply.model_status === "working" && reply.answer) {
      return clean(reply.answer);
    }
    // Not cleaned: where the check failed, a caution the model wrote itself is kept rather than removed.
    if (reply.model_status === "unchecked" && reply.model_text) {
      return String(reply.model_text).trim();
    }
    return "";
  }

  function formatChatPayload(payload) {
    const parts = [];
    const sources = Array.isArray(payload.sources) ? payload.sources : [];
    const refs = Array.isArray(payload.classical_refs) ? payload.classical_refs.filter((item) => item && typeof item === "object") : [];
    let answer = typeof payload.answer === "string" ? payload.answer.trim() : "";
    // The line that says the model was busy is for the logs, not the reader.
    if ((payload.model_status === "not_working" || payload.model_status === "unchecked") && answer.includes("\n\n")) answer = answer.slice(answer.indexOf("\n\n") + 2).trim();
    answer = answer.split("\n").filter((line) => !/^Ask again in a minute/i.test(line.trim())).join("\n").trim();
    if (/^Retrieved \d+ modern/i.test(answer) && payload.verse_summary) answer = payload.verse_summary;
    answer = answer.replace(/\s*\[\d+(?:\s*[,–-]\s*\d+)*\]/g, "").replace(/\s*Not medical advice\.?/gi, "");
    if (answer) parts.push(answer);
    if (!sources.length && !refs.length) return answer || "Not found.";
    const list = sourcesText(payload);
    if (list) parts.push(list);
    return parts.join("\n\n");
  }

  // A short list of what was found: name and year only (links and details are on the page).
  function sourcesText(payload) {
    const parts = [];
    const sources = Array.isArray(payload.sources) ? payload.sources : [];
    const refs = Array.isArray(payload.classical_refs) ? payload.classical_refs.filter((item) => item && typeof item === "object") : [];
    if (refs.length) {
      parts.push("Classical verses:\n" + refs.slice(0, 5).map((item) => `• ${[item.work, item.reference].filter(Boolean).join(", ")}`).join("\n")
        + (refs.length > 5 ? `\n…and ${refs.length - 5} more on the page.` : ""));
    }
    if (sources.length) {
      parts.push("Studies:\n" + sources.slice(0, 5).map((item) => `• ${item.title || "Study"}${item.year ? ` (${item.year})` : ""}`).join("\n")
        + (sources.length > 5 ? `\n…and ${sources.length - 5} more on the page.` : ""));
    }
    return parts.join("\n\n");
  }

  // Pasted text can carry a list number or code fences ("2. ```What is agni?"): they are not part of the question.
  function cleanQuestion(value) {
    return String(value || "").replace(/`{3,}[a-z]*/gi, " ").replace(/^\s*(\d+[.)]|[-*•])\s+/, "").replace(/\s+/g, " ").trim();
  }

  // The PDF is where the search starts. Its terms are searched as the prompt asks, the verses and studies found are put
  // together, and the answer is written from them; the PDF's own text goes along only as the passage being asked about.
  async function answerFromPdf(question, pdf, typing) {
    const plan = window.anvPdf.searches(question);
    const results = [];
    // Two at a time: the search server is small, and PubMed allows three requests a second.
    for (let i = 0; i < plan.length; i += 2) {
      const pair = plan.slice(i, i + 2);
      typing.say(`Searching for ${pair.map((s) => (s.term ? s.term.iast : "your question")).join(" and ")}…`);
      results.push(...await Promise.all(pair.map(async (search) => {
        try { return { ...search, found: await fetchChat(search.q) }; }
        catch (error) { console.warn("A search did not answer", error); return { ...search, found: null }; }
      })));
    }
    const payload = joinFound(results);
    payload.classical_refs.push(...window.anvPdf.passages(question));
    payload.pdf = pdf.name;
    payload.directions = directionsFrom(results);
    window.__lastResearch = payload;
    typing.say(plan.length ? foundLine({ ...payload, classical_refs: payload.classical_refs.filter((v) => !v.pdf) }) : `Reading ${pdf.name} for your question…`);
    const reply = await fetchSummary(question, payload, { onStoppable: (cancel) => typing.stoppable(cancel) });
    typing.remove();
    clearSuggestions();
    await appendAnswer(summaryText(reply) || "", { ...payload, ...(reply ? { model_status: reply.model_status } : {}) }, question);
    scrollChatToEnd();
  }

  // Several searches as one list: the same verse or study is kept once, and every study gets a new number that its
  // finding follows. The searches take turns, so one term cannot fill the list.
  function joinFound(results, { studies = 6, verses = 5 } = {}) {
    const out = { sources: [], findings: [], classical_refs: [], research_status: results.length && results.every((r) => !r.found) ? "unavailable" : undefined };
    const seen = new Set();
    const lists = results.map((r) => ({ studies: [...(r.found?.sources || [])], verses: [...(r.found?.classical_refs || [])], findings: r.found?.findings || [] }));
    for (let round = 0; round < 12; round += 1) {
      for (const list of lists) {
        const at = round, study = list.studies[at], verse = list.verses[at];
        const studyKey = study && String(study.pmid || study.doi || study.title || "").toLowerCase();
        if (studyKey && out.sources.length < studies && !seen.has(studyKey)) {
          seen.add(studyKey);
          const number = out.sources.length + 1, old = Number.isInteger(study.number) ? study.number : at + 1;
          out.sources.push({ ...study, number });
          list.findings.filter((f) => f.source === old).forEach((f) => out.findings.push({ ...f, source: number }));
        }
        const verseKey = verse && `${verse.work} ${verse.reference}`;
        if (verseKey && out.classical_refs.length < verses && !seen.has(verseKey)) { seen.add(verseKey); out.classical_refs.push(verse); }
      }
    }
    return out;
  }

  // Directions for research, one per term searched, each stated from what its own search returned. "Not found" is said of
  // this search only: it is a place to look, never a claim that no study exists.
  function directionsFrom(results) {
    return results.filter((r) => r.term && r.found).map(({ term, found }) => {
      const studies = found.sources || [], verses = found.classical_refs || [];
      const strong = studies.find((s) => /^(rct|meta_analysis|systematic_review)$/.test(s.study_type || "") || /randomi[sz]ed|systematic review|meta-analys/i.test(s.title || ""));
      const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
      const basis = `${count(verses.length, "classical passage", "classical passages")} and ${count(studies.length, "study", "studies")} found, by this name or a near modern word.`;
      const aside = found.search_stats?.studies_off_topic || 0;
      let ask;
      if (strong) ask = `A stronger study is already there (${strong.year || "year not given"}). Open question: does its result hold in another group or centre?`;
      else if (studies.length) ask = "None of these is a randomised trial or a pooled review. Open question: would a controlled study show the same?";
      else if (aside) ask = `${count(aside, "paper mentions", "papers mention")} it without being about it. Open question: what would a study on ${term.iast} itself measure?`;
      else if (verses.length) ask = `The texts speak of it, and no study turned up here. Open question: how could ${term.iast} be defined and measured in people?`;
      else ask = "Nothing turned up here. Try its other spellings before calling it a gap.";
      return { term, text: `${basis} ${ask}` };
    });
  }

  async function submitChatQuestion(rawQuestion) {
    const pdf = window.anvPdf?.attached();
    const question = cleanQuestion(rawQuestion);
    if (!question || chatPending) return;
    const shown = pdf ? window.anvPdf.label(rawQuestion) || question : question;

    chatPending = true;
    drawerSendButton.disabled = true;
    drawerChatInput.disabled = true;
    drawerSuggestions.hidden = true;
    appendChatMessage(shown, "user");
    drawerChatInput.value = "";
    drawerChatInput.style.height = "";
    const typingMessage = appendTypingIndicator();
    const mentorMode = pdf ? "" : wantsMentor(question);
    askedForTopic = false;

    if (mentorMode === "follow-up") {
      typingMessage.remove();
      try { await runMentorFollowUp(question); }
      finally {
        chatPending = false;
        drawerSendButton.disabled = false;
        drawerChatInput.disabled = false;
        drawerChatInput.focus();
      }
      return;
    }

    if (pdf) {
      typingMessage.say("Reading the PDF…");
      try {
        const asked = await window.anvPdf.prepare(rawQuestion);
        // What was read is shown first; the waiting message stays the last one.
        chatThread.append(typingMessage);
        if (asked) await answerFromPdf(asked, window.anvPdf.current(), typingMessage);
        else typingMessage.remove();
      }
      catch (error) {
        console.error("PDF answer failed", error);
        typingMessage.remove();
        appendChatMessage("The answer from the PDF did not arrive. The PDF is still attached: please send the question again.", "assistant");
      } finally {
        chatPending = false;
        drawerSendButton.disabled = false;
        drawerChatInput.disabled = false;
        drawerChatInput.focus();
      }
      return;
    }

    try {
      const answer = await getChatAnswer(question);
      if (mentorMode === "review" && window.__lastResearch && window.__lastResearch.mode !== "greeting") {
        typingMessage.remove();
        drawerSuggestions.hidden = true;
        await runMentorReview(question, window.__lastResearch);
        return;
      }
      const payload = window.__lastResearch;
      if (payload && payload.summary_pending) {
        // One message for the whole answer: the moving dots stay until AyurParam answers (or gives up), then one
        // bubble shows AyurParam's answer on top and the verses and studies under it.
        typingMessage.say(foundLine(payload));
        const reply = await fetchSummary(question, payload, {
          // The unchecked draft is not shown: a wrong reference read for a few seconds is still read.
          onStoppable: (cancel) => typingMessage.stoppable(cancel)
        });
        const text = summaryText(reply);
        const found = (payload.sources || []).length || (payload.classical_refs || []).length;
        typingMessage.remove();
        if ((text && !unknownWord(question, payload)) || found) await appendAnswer(text || "", payload, question);
        else {
          await appendDirection(question);
          showSuggestions(payload.suggestions);
        }
        scrollChatToEnd();
      } else {
        typingMessage.remove();
        await writeOut(appendChatMessage(answer, "assistant").querySelector("p"));
      }
    } catch (error) {
      console.error("AyurParam chat request failed", error);
      if (mentorMode === "review") {
        // The search failed: the mentor still runs, and says that no verse or study was found.
        typingMessage.remove();
        await runMentorReview(question, { sources: [], classical_refs: [], findings: [] });
        return;
      }
      // The search failed: AyurParam is still asked directly, and its answer is shown as general background.
      const reply = await fetchSummary(question, { sources: [], findings: [], classical_refs: [] }).catch(() => null);
      const text = summaryText(reply);
      typingMessage.remove();
      if (text) await appendAnswer(text, { sources: [], classical_refs: [], research_status: "unavailable" }, question);
      else await appendDirection(question);
    } finally {
      chatPending = false;
      drawerSendButton.disabled = false;
      drawerChatInput.disabled = false;
      drawerChatInput.focus();
    }
  }

  async function submitAskQuestion(question) {
    askPending = true;
    askSearchButton.disabled = true;
    askAnswerQuestion.textContent = question;
    askAnswerContent.textContent = "Generating an answer…";
    askAnswerContent.setAttribute("aria-busy", "true");
    askAnswerProgress.hidden = false;
    const expectedSeconds = 8;
    const startedAt = Date.now();
    const updateProgress = () => {
      const elapsed = (Date.now() - startedAt) / 1000;
      const progress = elapsed < expectedSeconds
        ? (elapsed / expectedSeconds) * 90
        : 90 + 9 * (1 - Math.exp(-(elapsed - expectedSeconds) / 10));
      askAnswerProgress.style.setProperty("--ap", `${progress}%`);
      askAnswerProgress.dataset.wait = `Thinking… ${elapsed.toFixed(1)}s`;
      askAnswerProgress.setAttribute("aria-valuenow", String(Math.floor(progress)));
      askAnswerProgress.setAttribute("aria-valuetext", `Thinking for ${elapsed.toFixed(1)} seconds`);
    };
    updateProgress();
    const progressTimer = window.setInterval(updateProgress, 100);
    askAnswerDialog.classList.add("is-loading");
    askAnswerDialog.showModal();

    try {
      const answer = await getChatAnswer(question);
      askAnswerProgress.style.setProperty("--ap", "100%");
      askAnswerProgress.setAttribute("aria-valuenow", "100");
      await new Promise((resolve) => window.setTimeout(resolve, 250));
      const payload = window.__lastResearch;
      window.fillCards?.(question, answer, payload);
      if (payload && payload.summary_pending) {
        // The page is shown now; AyurParam's answer replaces the plain line when it arrives.
        fetchSummary(question, payload).then((reply) => {
          if (window.__lastResearch !== payload) return;   // a newer question was asked meanwhile
          const merged = withSummary(payload, reply);
          window.__lastResearch = merged;
          window.fillCards?.(question, answer, merged);
        });
      }
      askAnswerDialog.classList.remove("is-loading");
      askAnswerDialog.close();
    } catch (error) {
      console.error("AyurParam search request failed", error);
      askAnswerContent.textContent = "The search did not answer this time. You can ask again in a minute, or use these searches now.";
      lookNext(askAnswerContent, projectTitle(question));
      askAnswerDialog.classList.remove("is-loading");
    } finally {
      window.clearInterval(progressTimer);
      askAnswerDialog.classList.remove("is-loading");
      askAnswerProgress.style.removeProperty("--ap");
      delete askAnswerProgress.dataset.wait;
      askAnswerProgress.removeAttribute("aria-valuenow");
      askAnswerProgress.setAttribute("aria-valuetext", "In progress");
      askPending = false;
      askSearchButton.disabled = false;
      askAnswerProgress.hidden = true;
      askAnswerContent.setAttribute("aria-busy", "false");
    }
  }

  tabButtons.forEach((button, index) => {
    button.addEventListener("click", () => activateTab(button.dataset.tab));
    button.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();

      let nextIndex = index;
      if (event.key === "ArrowRight") nextIndex = (index + 1) % tabButtons.length;
      if (event.key === "ArrowLeft") nextIndex = (index - 1 + tabButtons.length) % tabButtons.length;
      if (event.key === "Home") nextIndex = 0;
      if (event.key === "End") nextIndex = tabButtons.length - 1;
      activateTab(tabButtons[nextIndex].dataset.tab, true);
    });
  });

  menuButton?.addEventListener("click", () => {
    setSidebar(!sidebar.classList.contains("is-open"));
  });

  sidebarScrim?.addEventListener("click", () => setSidebar(false));
  chatLauncher?.addEventListener("click", () => {
    const isOpen = document.body.classList.contains("chat-is-open");
    setChatDrawer(!isOpen, chatLauncher);
  });
  chatCloseButton?.addEventListener("click", () => setChatDrawer(false));
  chatBackdrop?.addEventListener("click", () => setChatDrawer(false));
  askAnswerClose?.addEventListener("click", () => askAnswerDialog.close());
  askAnswerDialog?.addEventListener("close", () => askTrigger?.focus({ preventScroll: true }));

  askTrigger?.addEventListener("click", (event) => {
    askOpenedByKeyboard = event.detail === 0; // a keyboard-activated click reports detail 0
    setAskStrip(!isAskOpen());
  });

  askStrip?.addEventListener("submit", (event) => {
    event.preventDefault();
    const question = cleanQuestion(askInput.value);

    if (!question) {
      askInput.focus({ preventScroll: true });
      showToast("Type a question first.");
      return;
    }

    if (chatPending || askPending) {
      showToast("Please wait for the current response to finish.");
      return;
    }

    askInput.value = "";
    setAskStrip(false);
    submitAskQuestion(question);
  });

  // A press anywhere outside the strip and its trigger dismisses it. The typed text is kept.
  document.addEventListener("pointerdown", (event) => {
    if (!isAskOpen()) return;
    if (askStrip.contains(event.target) || askTrigger.contains(event.target)) return;
    setAskStrip(false);
  });

  askInput?.addEventListener("input", () => {
    if (isAskOpen()) fitAskStrip({ animate: true });
  });

  sidebar?.addEventListener("scroll", () => {
    // The decorative arcs give the sidebar a hidden sideways overflow. If anything scrolls it
    // (selection drag, focus), the Ask pill would drift away from the strip, so pin it at 0.
    if (sidebar.scrollLeft) sidebar.scrollLeft = 0;
    if (isAskOpen()) placeAskStrip();
  }, { passive: true });

  drawerChatForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    submitChatQuestion(drawerChatInput.value);
  });

  drawerChatInput?.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      drawerChatForm.requestSubmit();
    }
  });

  drawerChatInput?.addEventListener("input", () => {
    if (drawerSuggestions && drawerChatInput.value.trim()) drawerSuggestions.hidden = true;   // typing hides the ideas
    drawerChatInput.style.height = "auto";
    drawerChatInput.style.height = `${Math.min(drawerChatInput.scrollHeight, 112)}px`;
  });

  document.querySelectorAll("[data-chat-prompt]").forEach((button) => {
    button.addEventListener("click", () => submitChatQuestion(button.dataset.chatPrompt));
  });
  // A returning reader sees their own topics first; a new one keeps the three starting questions.
  showSuggestions(window.anvPersonal?.ideas());

  // For the PDF and personal files: ask in this chat, or say something in it.
  window.anvChat = {
    ask(question) { setChatDrawer(true); submitChatQuestion(question); },
    open() { setChatDrawer(true); },
    note(text) { appendChatMessage(text, "assistant"); scrollChatToEnd(); },
    pdfRead({ name, text, terms, refs, found, device, title }, view) {
      const message = appendChatMessage(`Read from ${name}${title ? ` (${title.replace(/^T\d\s*/, "")})` : ""}.${device ? " This came from a scan, so some letters may be wrong: press the marked words below to correct them." : ""}`, "assistant");
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = view ? "Text that was read" : "Text read from the PDF";
      const body = document.createElement("div");
      body.className = "drawer-pdftext";
      body.textContent = text;
      details.append(summary, view || body);
      details.open = Boolean(view && device);
      const lines = [];
      if (terms.length) lines.push(["Will be searched: ", terms.map((t) => ({ label: t.iast }))]);
      if (found?.length) lines.push(["Verses recognised in it: ", found]);
      if (refs.length) lines.push(["References printed in it: ", refs]);
      message.querySelector("p").after(...lines.map(([head, items]) => {
        const p = document.createElement("p");
        const strong = document.createElement("strong");
        strong.textContent = head;
        p.append(strong);
        items.forEach((item, i) => p.append(i ? ", " : "", item.url ? anchorTo(item.url, item.label) : item.label));
        return p;
      }), details);
      clearSuggestions();
      scrollChatToEnd();
    }
  };

  window.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;

    if (document.body.classList.contains("chat-is-open")) {
      setChatDrawer(false);
      return;
    }

    if (isAskOpen()) {
      event.preventDefault(); // keep the typed text instead of the browser's native search-field clear
      setAskStrip(false, { restoreFocus: true });
      return;
    }

    if (sidebar.classList.contains("is-open")) {
      setSidebar(false);
      menuButton?.focus();
    }
  });

  window.addEventListener("resize", () => {
    if (window.innerWidth > 820 && sidebar.classList.contains("is-open")) setSidebar(false);

    if (isAskOpen()) {
      placeAskStrip();
      askBaseWidth = measureAskBase();
      fitAskStrip({ animate: true });
    }
  });

  document.querySelectorAll("[data-topic], [data-personal]").forEach((button) => button.addEventListener("click", () => setSidebar(false)));

  document.querySelectorAll("[data-open-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      activateTab(button.dataset.openTab);
      setSidebar(false);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  activateTab("integrated");
  window.setTimeout(() => {
    window.requestAnimationFrame(() => document.body.classList.add("chat-launcher-ready"));
  }, 180);
})();
