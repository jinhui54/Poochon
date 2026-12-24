(() => {
  "use strict";

  document.querySelectorAll(".preview-tabs, [data-tabs]").forEach(tablist => {
    const tabs = Array.from(tablist.querySelectorAll("[role=tab]"));
    const panels = tabs.map(tab => document.getElementById(tab.getAttribute("aria-controls")));

    function selectTab(index) {
      tabs.forEach((tab, position) => {
        const selected = index === position;
        tab.setAttribute("aria-selected", selected);
        tab.tabIndex = selected ? 0 : -1;
        panels[position].hidden = !selected;
      });
    }

    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => selectTab(index));
    });
    tablist.addEventListener("keydown", event => {
      const index = tabs.indexOf(event.target);
      if (index < 0) return;
      let next;
      switch (event.key) {
        case "ArrowLeft": next = (index - 1 + tabs.length) % tabs.length; break;
        case "ArrowRight": next = (index + 1) % tabs.length; break;
        case "Home": next = 0; break;
        case "End": next = tabs.length - 1; break;
        default: return;
      }
      event.preventDefault();
      selectTab(next);
      tabs[next].focus();
    });
    selectTab(Math.max(0, tabs.findIndex(tab => tab.getAttribute("aria-selected") === "true")));
    tablist.hidden = false;
  });

  const nextSteps = document.getElementById("download-next");
  const nextStepsTitle = document.getElementById("download-next-title");
  if (nextSteps && nextStepsTitle) {
    document.querySelectorAll("[data-download-kit]").forEach(link => {
      link.addEventListener("click", () => {
        nextSteps.hidden = false;
        nextStepsTitle.focus();
      });
    });
  }

  document.querySelectorAll("[data-copy-target]").forEach(control => {
    const input = document.getElementById(control.dataset.copyTarget);
    const status = document.getElementById(control.dataset.copyStatus);
    if (!input || !status) return;
    control.hidden = false;
    control.addEventListener("click", async event => {
      event.preventDefault();
      try {
        await navigator.clipboard.writeText(input.value);
        status.textContent = "Copied.";
      } catch {
        const disclosure = input.closest("details");
        if (disclosure) disclosure.open = true;
        input.focus();
        input.select();
        status.textContent = "Prompt selected. Copy it with your device’s copy command.";
      }
    });
  });
})();
