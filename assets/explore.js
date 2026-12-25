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
  const signInOverlay = document.querySelector("#signInOverlay");
  const signInModal = document.querySelector("#signInModal");
  const signInClose = document.querySelector("#signInClose");
  const signInForm = document.querySelector("#signInForm");
  const signInEmail = document.querySelector("#signInEmail");
  const signInPassword = document.querySelector("#signInPassword");
  const passwordToggle = document.querySelector("#passwordToggle");
  const continueAsGuest = document.querySelector("#continueAsGuest");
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
  let signInHideTimer;
  let chatBackdropTimer;
  let chatPending = false;
  let askPending = false;
  let lastChatTrigger = chatLauncher;
  const chatTransitionDuration = 1500;
  const signInTransitionDuration = 460;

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
    const signInOpen = document.body.classList.contains("signin-is-open");
    document.body.style.overflow = sidebarOpen || chatOpen || signInOpen ? "hidden" : "";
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

  function setSignInModal(open) {
    window.clearTimeout(signInHideTimer);

    if (open) {
      setSidebar(false);
      signInOverlay.hidden = false;
      void signInOverlay.offsetWidth;
    }

    document.body.classList.toggle("signin-is-open", open);
    signInOverlay?.setAttribute("aria-hidden", String(!open));
    syncBodyScroll();

    if (open) {
      window.setTimeout(() => signInEmail?.focus(), signInTransitionDuration);
      return;
    }

    signInHideTimer = window.setTimeout(() => {
      if (!document.body.classList.contains("signin-is-open")) signInOverlay.hidden = true;
    }, signInTransitionDuration);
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
  function numberedSources(payload) {
    const studies = (Array.isArray(payload.sources) ? payload.sources : []).filter((item) => item && typeof item === "object");
    const verses = (Array.isArray(payload.classical_refs) ? payload.classical_refs : []).filter((item) => item && typeof item === "object");
    // Keyed by the number AyurParam was given; shown as the position in the list (1, 2, 3 …) so no number is skipped.
    const byNumber = new Map();
    studies.forEach((item, index) => byNumber.set(Number.isInteger(item.number) ? item.number : index + 1, { kind: "study", item, index, shown: index + 1 }));
    verses.forEach((item, index) => byNumber.set(studies.length + index + 1, { kind: "verse", item, index, shown: studies.length + index + 1 }));
    return { studies, verses, byNumber };
  }
  function appendAnswer(text, payload) {
    const message = document.createElement("article");
    message.className = "drawer-message drawer-message--assistant";
    message.append(createAssistantAvatar());
    const bubble = document.createElement("div");
    bubble.className = "drawer-answer";
    const { studies, verses, byNumber } = numberedSources(payload || {});
    const verseItems = [];

    if (String(text || "").trim()) {
      const p = document.createElement("p");
      // "[1]" or "[1, 3]" become small links: a study opens its page, a verse opens below.
      // Numbers with no source behind them are removed first, with the space before them.
      const tidy = String(text).trim()
        .replace(/\s*\[(\d+(?:\s*[,–-]\s*\d+)*)\]/g, (all, inner) => (inner.split(/\s*[,–-]\s*/).some((n) => byNumber.has(Number(n))) ? all : ""))
        .replace(/\s+([.,;:!?])/g, "$1");
      tidy.split(/(\[\d+(?:\s*[,–-]\s*\d+)*\])/).forEach((part) => {
        const cite = part.match(/^\[(.+)\]$/);
        if (!cite) { if (part) p.append(document.createTextNode(part)); return; }
        const numbers = cite[1].split(/\s*[,–-]\s*/).map(Number).filter(Number.isInteger);
        const known = numbers.filter((n) => byNumber.has(n));
        if (!known.length) return;   // a number with no source behind it is dropped
        known.forEach((n) => {
          const entry = byNumber.get(n);
          const label = `[${entry.shown}]`;
          if (entry.kind === "study") {
            const href = studyLink(entry.item);
            const title = [entry.item.title, entry.item.year].filter(Boolean).join(", ");
            p.append(href ? anchorTo(href, label, title) : document.createTextNode(label));
          } else {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "drawer-cite";
            button.textContent = label;
            button.title = [entry.item.work, entry.item.reference].filter(Boolean).join(", ");
            button.addEventListener("click", () => {
              const target = verseItems[entry.index];
              if (target) { target.open = true; target.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
            });
            p.append(button);
          }
        });
      });
      bubble.append(p);
    }

    const section = (heading) => {
      const h = document.createElement("p");
      h.className = "drawer-ref-head";
      h.textContent = heading;
      bubble.append(h);
    };
    // Ayurveda side.
    section("Ayurveda reference");
    if (verses.length) {
      if (payload.verse_summary) {
        const lead = document.createElement("p");
        lead.className = "drawer-ref-lead";
        lead.textContent = payload.verse_summary;
        bubble.append(lead);
      }
      verses.slice(0, 6).forEach((item, index) => {
        const details = document.createElement("details");
        details.className = "drawer-ref";
        const summary = document.createElement("summary");
        summary.textContent = `[${studies.length + index + 1}] ${[item.work, item.reference].filter(Boolean).join(", ") || "Classical verse"}`;
        details.append(summary);
        if (item.text) {
          const verse = document.createElement("p");
          verse.className = "drawer-verse";
          verse.lang = "sa";
          verse.textContent = item.text;
          details.append(verse);
        }
        const edition = httpsOnly(item.url);
        if (edition) details.append(anchorTo(edition, "Open the source edition"));
        bubble.append(details);
        verseItems[index] = details;
      });
    } else {
      const none = document.createElement("p");
      none.className = "drawer-ref-lead";
      none.textContent = "No classical verse was found for this question.";
      bubble.append(none);
    }
    // Modern research side.
    section("Modern research reference");
    if (studies.length) {
      const list = document.createElement("ul");
      list.className = "drawer-ref-list";
      studies.slice(0, 6).forEach((item, index) => {
        const li = document.createElement("li");
        const label = `[${index + 1}] ${item.title || "Study"}${item.year ? ` (${item.year})` : ""}`;
        const href = studyLink(item);
        li.append(href ? anchorTo(href, label) : document.createTextNode(label));
        list.append(li);
      });
      bubble.append(list);
    } else {
      const none = document.createElement("p");
      none.className = "drawer-ref-lead";
      none.textContent = "No modern study was found for this question.";
      bubble.append(none);
    }

    message.append(bubble);
    chatThread.append(message);
    scrollChatToEnd();
    return message;
  }

  // ---------------------------------------------------------------------------------------------------------------
  // Research mentor. A research question (or a topic named after the greeting) gets the steps of a PhD-level review,
  // one request per step so each has AyurParam's whole time: 1 concept with its verses, 2 the studies found (listed from
  // the records, with their kind), 3 research gaps, 4 links to modern science, 5 three PhD topics. Steps 6 (roadmap),
  // 7 (GO / REVISE / NO-GO) and 8 (explain in simple Hindi) come on request and use the earlier answer.
  const RESEARCH_WORDS = /\b(research|phd|ph\.d|gaps?|thesis|investigat\w*|literature|unexplored|novel\w*|hypothes\w*|methodolog\w*|go\/no-go|no-go)\b|शोध|अनुसंधान|रिसर्च/i;
  const QUICK_START = /^(what|how|why|when|which|who|is|are|can|does|do|kya|kaise|kyon|kyu|kab|kaun)\b/i;
  const FOLLOW_UP = /\b(this|that|these|above|it|previous|ye|yah|yeh|isko|iska|iske|upar|wala)\b|इस|ऊपर|इसे/i;
  let mentor = null;                 // the last research review: { topic, research, texts }
  let askedForTopic = true;          // the greeting asks which topic to investigate

  function studyKindOf(item) {
    const title = String(item?.title || "").toLowerCase();
    const type = String(item?.study_type || "").toLowerCase();
    if (/protocol/.test(title) || type === "protocol") return "Protocol (no results yet)";
    if (/editorial|commentary|perspective|opinion|letter/.test(title) || /editorial|comment|letter/.test(type)) return "Editorial or opinion";
    if (/systematic review|meta-analys|scoping review/.test(title) || /systematic|meta/.test(type)) return "Systematic review";
    if (/review|roadmap|overview/.test(title) || type === "review") return "Review";
    if (/randomi[sz]ed|controlled trial|\brct\b/.test(title) || /rct|randomized/.test(type)) return "Randomised trial";
    if (/trial|clinical study|pilot|feasibility/.test(title) || /trial|clinical/.test(type)) return "Clinical study";
    if (/case report|case series/.test(title) || /case/.test(type)) return "Case report";
    if (/\brats?\b|\bmice\b|in vitro|in vivo|animal/.test(title)) return "Laboratory study";
    return "Study";
  }

  function mentorStepFor(question) {
    if (/\b(go|no-go|revise|worth|evaluate|evaluation|feasib\w*|duplicat\w*)\b/i.test(question)) return "verdict";
    if (/\b(roadmap|how to conduct|how do i do|plan|step 6)\b/i.test(question)) return "roadmap";
    if (/\b(topics?|step 5)\b/i.test(question) && !/\bexplain|samjha/i.test(question)) return "topics";
    return "explain";
  }

  function wantsMentor(question) {
    if (mentor && FOLLOW_UP.test(question) && (RESEARCH_WORDS.test(question) || /explain|samjha|analy[sz]e|paper|evaluate|simple hindi|step/i.test(question))) return "follow-up";
    if (RESEARCH_WORDS.test(question)) return "review";
    const words = question.trim().split(/\s+/).length;
    if (askedForTopic && words <= 6 && !QUICK_START.test(question.trim())) return "review";
    return "";
  }

  async function fetchMentorStep(step, topic, research, context) {
    for (let attempt = 1; attempt <= 2; attempt += 1) {
      const started = Date.now();
      const stop = new AbortController();
      const timer = window.setTimeout(() => stop.abort(), 58000);
      try {
        const response = await fetch("/api/mentor", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ topic, step, research, context: context || "" }),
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

  // The studies and verses as the mentor uses them: numbered by position, each study with its findings as an abstract.
  function mentorResearch(payload) {
    const findings = Array.isArray(payload.findings) ? payload.findings : [];
    const studies = (Array.isArray(payload.sources) ? payload.sources : []).filter((x) => x && typeof x === "object").slice(0, 8)
      .map((item, index) => {
        const original = Number.isInteger(item.number) ? item.number : index + 1;
        const abstract = findings.filter((f) => f && f.source === original && typeof f.text === "string").map((f) => f.text).join(" ").slice(0, 600);
        return { ...item, number: index + 1, abstract };
      });
    const verses = (Array.isArray(payload.classical_refs) ? payload.classical_refs : []).filter((x) => x && typeof x === "object").slice(0, 6);
    return { sources: studies, classical_refs: verses, findings: [], verse_summary: payload.verse_summary || "" };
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

  function waitingDots(body) {
    const dots = document.createElement("span");
    dots.className = "drawer-typing-dots";
    dots.setAttribute("aria-label", "AyurParam is writing this step");
    dots.append(document.createElement("i"), document.createElement("i"), document.createElement("i"));
    body.append(dots);
    scrollChatToEnd();
    return dots;
  }

  // Text with [n] links, for a step. A study number opens its page; a verse number opens the verse in Step 1.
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

  async function modelStep(bubble, heading, step, topic, research, verseItems, context) {
    const body = mentorSection(bubble, heading);
    const dots = waitingDots(body);
    const text = await fetchMentorStep(step, topic, research, context);
    dots.remove();
    if (text) body.append(citedParagraph(text, research, verseItems));
    else {
      const none = document.createElement("p");
      none.className = "drawer-ref-lead";
      none.textContent = "AyurParam could not write this step right now. You can ask for it again below.";
      body.append(none);
    }
    scrollChatToEnd();
    return text;
  }

  async function runMentorReview(topic, payload) {
    const research = mentorResearch(payload);
    const studies = research.sources;
    const verses = research.classical_refs;
    mentor = { topic, research, texts: {} };
    const bubble = mentorBubble(`Research mentor: ${topic}`);
    const verseItems = [];

    // Step 1: the concept and its verses (the verses are listed from the records; AyurParam explains them).
    const step1 = mentorSection(bubble, "Step 1: The Ayurvedic concept");
    if (verses.length) {
      if (research.verse_summary) {
        const lead = document.createElement("p");
        lead.className = "drawer-ref-lead";
        lead.textContent = research.verse_summary;
        step1.append(lead);
      }
      verses.forEach((item, index) => {
        const details = document.createElement("details");
        details.className = "drawer-ref";
        const summary = document.createElement("summary");
        summary.textContent = `[${studies.length + index + 1}] ${[item.work, item.reference].filter(Boolean).join(", ") || "Classical verse"}`;
        details.append(summary);
        if (item.text) {
          const verse = document.createElement("p");
          verse.className = "drawer-verse";
          verse.lang = "sa";
          verse.textContent = item.text;
          details.append(verse);
        }
        const edition = httpsOnly(item.url);
        if (edition) details.append(anchorTo(edition, "Open the source edition"));
        step1.append(details);
        verseItems[index] = details;
      });
    } else {
      const none = document.createElement("p");
      none.className = "drawer-ref-lead";
      none.textContent = "Our search found no classical verse for this topic, so no classical reference is given.";
      step1.append(none);
    }
    const dots1 = waitingDots(step1);
    mentor.texts.concept = await fetchMentorStep("concept", topic, research, "");
    dots1.remove();
    if (mentor.texts.concept) step1.append(citedParagraph(mentor.texts.concept, research, verseItems));

    // Step 2: what research the search found, from the records themselves (never written by the model).
    const step2 = mentorSection(bubble, "Step 2: Existing research found");
    if (studies.length) {
      const list = document.createElement("ul");
      list.className = "drawer-ref-list";
      studies.forEach((item, index) => {
        const li = document.createElement("li");
        const label = `[${index + 1}] ${item.title || "Study"}${item.year ? ` (${item.year})` : ""}${item.journal ? `, ${item.journal}` : ""}`;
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
    const note = document.createElement("p");
    note.className = "drawer-ref-lead";
    note.textContent = studies.length <= 2
      ? `Our search found only ${studies.length === 0 ? "no study" : studies.length === 1 ? "1 study" : "2 studies"}. That does not prove the topic is unexplored; check PubMed, CTRI and ClinicalTrials.gov before deciding.`
      : `These ${studies.length} records are what one search found, not the whole literature.`;
    step2.append(note);

    // Steps 3 to 5, one request each.
    mentor.texts.gaps = await modelStep(bubble, "Step 3: Research gaps", "gaps", topic, research, verseItems, mentor.texts.concept);
    mentor.texts.connections = await modelStep(bubble, "Step 4: Links to modern science (A classical, B hypothesis, C supported)", "connections", topic, research, verseItems, "");
    mentor.texts.topics = await modelStep(bubble, "Step 5: Three PhD-level topics", "topics", topic, research, verseItems, mentor.texts.gaps);
    showSuggestions(["Step 6: Roadmap for the best topic", "Step 7: GO, REVISE or NO-GO for this topic?", "Explain these research gaps in simple Hindi"]);
  }

  async function runMentorFollowUp(question) {
    const step = mentorStepFor(question);
    const headings = { verdict: "Step 7: Is it worth pursuing?", roadmap: "Step 6: Research roadmap", topics: "Step 5: Three PhD-level topics", explain: "Step 8: Explained simply" };
    const context = [question, mentor.texts.topics, mentor.texts.gaps, mentor.texts.concept].filter(Boolean).join("\n\n").slice(0, 3000);
    const bubble = mentorBubble(`Research mentor: ${mentor.topic}`);
    const text = await modelStep(bubble, headings[step], step, mentor.topic, mentor.research, [], context);
    if (text) mentor.texts[step] = text;
    if (step === "verdict") showSuggestions(["Step 6: Roadmap for the best topic", "Explain this decision in simple Hindi"]);
    else if (step === "roadmap") showSuggestions(["Step 7: GO, REVISE or NO-GO for this topic?", "Explain this roadmap in simple Hindi"]);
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
    bubble.append(dots);
    message.append(bubble);
    chatThread.append(message);
    scrollChatToEnd();
    return message;
  }

  // The reader's prakriti and age group (optional), kept on this device only and sent with each question.
  const PROFILE_KEY = "anvesha_profile";
  function readProfile() {
    try {
      const saved = JSON.parse(window.localStorage.getItem(PROFILE_KEY) || "{}");
      return saved && typeof saved === "object" ? saved : {};
    } catch {
      return {};
    }
  }
  function setupProfile() {
    const prakriti = document.querySelector("#profilePrakriti");
    const age = document.querySelector("#profileAge");
    if (!prakriti || !age) return;
    const saved = readProfile();
    if (saved.prakriti) prakriti.value = saved.prakriti;
    if (saved.age) age.value = saved.age;
    const save = () => {
      try {
        window.localStorage.setItem(PROFILE_KEY, JSON.stringify({ prakriti: prakriti.value || "", age: age.value || "" }));
      } catch { /* private mode: the choice is kept for this page only */ }
    };
    prakriti.addEventListener("change", save);
    age.addEventListener("change", save);
  }
  setupProfile();

  // Questions the server suggests when nothing was found: shown as buttons under the answer.
  function showSuggestions(list) {
    if (!drawerSuggestions || !Array.isArray(list) || !list.length) return;
    drawerSuggestions.textContent = "";
    list.slice(0, 3).forEach((prompt) => {
      if (typeof prompt !== "string" || !prompt.trim()) return;
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = prompt;
      button.addEventListener("click", () => submitChatQuestion(prompt));
      drawerSuggestions.append(button);
    });
    drawerSuggestions.hidden = false;
  }

  async function getChatAnswer(question) {
    const profile = readProfile();
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ data: [question, []], summary: "later", ...(profile.prakriti || profile.age ? { profile } : {}) })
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
  async function fetchSummary(question, payload) {
    const profile = readProfile();
    const research = { sources: payload.sources || [], findings: payload.findings || [], classical_refs: payload.classical_refs || [] };
    for (let attempt = 1; attempt <= 2; attempt += 1) {
      const started = Date.now();
      const stop = new AbortController();
      const timer = window.setTimeout(() => stop.abort(), 58000);
      try {
        const response = await fetch("/api/summary", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question, research, ...(profile.prakriti || profile.age ? { profile } : {}) }),
          signal: stop.signal
        });
        const reply = response.ok ? await response.json() : null;
        if (reply && (reply.model_status === "working" || (reply.model_status === "unchecked" && reply.model_text))) return reply;
        if (reply && reply.model_status === "off") return null;
      } catch (error) {
        console.warn("AyurParam summary request failed", error);
      } finally {
        window.clearTimeout(timer);
      }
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
    if (reply.model_status === "working" && reply.answer) {
      return clean(reply.answer);
    }
    if (reply.model_status === "unchecked" && reply.model_text) {
      return clean(reply.model_text);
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

  async function submitChatQuestion(rawQuestion) {
    const question = cleanQuestion(rawQuestion);
    if (!question || chatPending) return;

    chatPending = true;
    drawerSendButton.disabled = true;
    drawerChatInput.disabled = true;
    drawerSuggestions.hidden = true;
    appendChatMessage(question, "user");
    drawerChatInput.value = "";
    drawerChatInput.style.height = "";
    const typingMessage = appendTypingIndicator();
    const mentorMode = wantsMentor(question);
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
        const reply = await fetchSummary(question, payload);
        const text = summaryText(reply);
        const found = (payload.sources || []).length || (payload.classical_refs || []).length;
        typingMessage.remove();
        if (text) appendAnswer(text, payload);
        else if (found) appendAnswer("", payload);
        else {
          appendChatMessage("Not found, and AyurParam could not answer this right now. Try a simpler word or one of the questions below.", "assistant");
          showSuggestions(payload.suggestions);
        }
        scrollChatToEnd();
      } else {
        typingMessage.remove();
        appendChatMessage(answer, "assistant");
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
      if (text) appendAnswer(text, { sources: [], classical_refs: [] });
      else appendChatMessage("I could not get a response right now. Please try again in a little while.", "error");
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
      askAnswerContent.textContent = "I could not get a response right now. Please try again in a little while.";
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
  signInClose?.addEventListener("click", () => setSignInModal(false));
  continueAsGuest?.addEventListener("click", () => {
    signInForm?.reset();
    setSignInModal(false);
  });
  signInOverlay?.addEventListener("click", (event) => {
    if (event.target === signInOverlay) setSignInModal(false);
  });
  signInForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!signInForm.checkValidity()) {
      signInForm.reportValidity();
      return;
    }

    signInForm.reset();
    setSignInModal(false);
    showToast("Sign-in interface is ready. Connect an authentication backend to enable accounts.");
  });
  passwordToggle?.addEventListener("click", () => {
    const showPassword = signInPassword.type === "password";
    signInPassword.type = showPassword ? "text" : "password";
    passwordToggle.textContent = showPassword ? "Hide" : "Show";
    passwordToggle.setAttribute("aria-label", showPassword ? "Hide password" : "Show password");
  });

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

  window.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;

    if (document.body.classList.contains("signin-is-open")) {
      setSignInModal(false);
      return;
    }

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

  document.querySelectorAll("[data-topic]").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll("[data-topic]").forEach((item) => item.classList.remove("is-active"));
      button.classList.add("is-active");
      setSidebar(false);
      const areaName = button.querySelector("span")?.textContent.trim();
      showToast(areaName ? `Focus area: ${areaName}` : "Focus area selected.");
    });
  });

  document.querySelectorAll("[data-open-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      activateTab(button.dataset.openTab);
      setSidebar(false);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  document.querySelectorAll("[data-scroll-to]").forEach((button) => {
    button.addEventListener("click", () => {
      activateTab("integrated");
      const targetId = button.dataset.scrollTo;
      window.setTimeout(() => {
        document.querySelector(`#${targetId}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 20);
      setSidebar(false);
    });
  });

  document.querySelectorAll("[data-toast]").forEach((button) => {
    button.addEventListener("click", () => showToast(button.dataset.toast));
  });

  activateTab("integrated");
  window.setTimeout(() => {
    window.requestAnimationFrame(() => document.body.classList.add("chat-launcher-ready"));
  }, 180);
  window.setTimeout(() => {
    if (!document.body.classList.contains("chat-is-open")) setSignInModal(true);
  }, 900);
})();
