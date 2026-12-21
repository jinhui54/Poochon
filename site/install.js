(() => {
  "use strict";
  const prompt = document.getElementById("agent-install-prompt");
  const button = document.getElementById("copy-install-prompt");
  const status = document.getElementById("copy-install-status");
  button.hidden = false;
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(prompt.value);
      status.textContent = "Copied. Paste the instruction into Codex.";
    } catch {
      prompt.focus();
      prompt.select();
      status.textContent = "Copy is unavailable here. Use your device’s copy command on the selected instruction.";
    }
  });
})();
