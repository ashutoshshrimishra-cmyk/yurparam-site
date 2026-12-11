(() => {
  "use strict";

  const tabButtons = Array.from(document.querySelectorAll("[data-tab]"));
  const tabPanels = Array.from(document.querySelectorAll(".tab-panel"));
  const questionForm = document.querySelector("#questionForm");
  const questionInput = document.querySelector("#questionInput");
  const askButton = document.querySelector("#askButton");
  const resultContext = document.querySelector("#resultContext");
  const sidebar = document.querySelector("#sidebar");
  const menuButton = document.querySelector("#menuButton");
  const sidebarScrim = document.querySelector("#sidebarScrim");
  const toast = document.querySelector("#toast");
  const chatDrawer = document.querySelector("#chatDrawer");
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
  let toastTimer;
  let signInHideTimer;
  let chatBackdropTimer;
  let chatPending = false;
  let lastChatTrigger = chatLauncher;
  const chatTransitionDuration = 1500;
  const signInTransitionDuration = 460;

  const topicQuestions = {
    sleep: "What is the ideal time to wake up?",
    skin: "How do Ayurveda and modern research approach daily skin care?",
    lifestyle: "What should a balanced morning Dinacharya include?",
    prevention: "Which daily habits support preventive health?",
    other: "Compare an Ayurveda concept with modern research"
  };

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
      lastChatTrigger = trigger ?? chatLauncher;
      if (chatBackdrop) {
        chatBackdrop.hidden = false;
        void chatBackdrop.offsetWidth;
      }
    }

    document.body.classList.toggle("chat-is-open", open);
    chatDrawer?.setAttribute("aria-hidden", String(!open));
    chatLauncher?.setAttribute("aria-expanded", String(open));
    document.querySelectorAll("[data-open-chat]").forEach((button) => {
      button.setAttribute("aria-expanded", String(open));
    });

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

  async function getChatAnswer(question) {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ data: [question, []] })
    });

    const responseText = await response.text();
    let payload;
    try {
      payload = JSON.parse(responseText);
    } catch {
      throw new Error(`Unexpected response (${response.status})`);
    }

    if (!response.ok || typeof payload.answer !== "string" || !payload.answer.trim()) {
      throw new Error(payload.error || `Request failed (${response.status})`);
    }

    return payload.answer.trim();
  }

  async function submitChatQuestion(rawQuestion) {
    const question = rawQuestion.trim();
    if (!question || chatPending) return;

    chatPending = true;
    drawerSendButton.disabled = true;
    drawerChatInput.disabled = true;
    drawerSuggestions.hidden = true;
    appendChatMessage(question, "user");
    drawerChatInput.value = "";
    drawerChatInput.style.height = "";
    const typingMessage = appendTypingIndicator();

    try {
      const answer = await getChatAnswer(question);
      typingMessage.remove();
      appendChatMessage(answer, "assistant");
    } catch (error) {
      console.error("AyurParam chat request failed", error);
      typingMessage.remove();
      appendChatMessage("Abhi response nahi mil pa raha hai. Kripya thodi der baad dobara try karein.", "error");
    } finally {
      chatPending = false;
      drawerSendButton.disabled = false;
      drawerChatInput.disabled = false;
      drawerChatInput.focus();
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

  questionForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    const question = questionInput.value.trim();

    if (!question) {
      questionInput.focus();
      showToast("Type a question to explore.");
      return;
    }

    const label = askButton.querySelector("span");
    askButton.disabled = true;
    if (label) label.textContent = "Preparing";

    window.setTimeout(() => {
      activateTab("integrated");
      resultContext.replaceChildren();
      const prefix = document.createElement("span");
      prefix.textContent = "Integrated response for ";
      resultContext.append(prefix, `“${question}”`);
      askButton.disabled = false;
      if (label) label.textContent = "Ask AI";
      showToast("Frontend demo updated. Open AyurParam Chat for a generated response.");
    }, 520);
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

  document.querySelectorAll("[data-open-chat]").forEach((button) => {
    button.addEventListener("click", () => setChatDrawer(true, button));
  });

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

    if (sidebar.classList.contains("is-open")) {
      setSidebar(false);
      menuButton?.focus();
    }
  });

  window.addEventListener("resize", () => {
    if (window.innerWidth > 820 && sidebar.classList.contains("is-open")) setSidebar(false);
  });

  document.querySelectorAll("[data-topic]").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll("[data-topic]").forEach((item) => item.classList.remove("is-active"));
      button.classList.add("is-active");
      questionInput.value = topicQuestions[button.dataset.topic] ?? topicQuestions.other;
      questionInput.focus();
      setSidebar(false);
      showToast("Focus area selected. Edit the question or choose Ask AI.");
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
