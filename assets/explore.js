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
  let toastTimer;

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
      showToast("Frontend demo updated. Connect this form to an AI endpoint for generated answers.");
    }, 520);
  });

  function setSidebar(open) {
    sidebar.classList.toggle("is-open", open);
    menuButton?.setAttribute("aria-expanded", String(open));
    if (sidebarScrim) sidebarScrim.hidden = !open;
    document.body.style.overflow = open ? "hidden" : "";
  }

  menuButton?.addEventListener("click", () => {
    setSidebar(!sidebar.classList.contains("is-open"));
  });

  sidebarScrim?.addEventListener("click", () => setSidebar(false));

  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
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
})();
