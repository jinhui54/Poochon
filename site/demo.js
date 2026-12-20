(() => {
  "use strict";
  const input = document.getElementById("returned");
  const shown = document.getElementById("shown");
  const exact = document.getElementById("exact");
  const rebate = document.getElementById("rebate");
  const verdict = document.getElementById("demo-verdict");
  let started = false;
  let completed = false;
  let installed = false;
  const event = name => {
    try { window.poochonEvent?.(name); } catch (_) { /* Analytics must not affect the page. */ }
  };
  event("Landing Viewed");
  function render() {
    const count = input.valueAsNumber;
    if (!Number.isInteger(count) || count < 0 || count > 2000) {
      verdict.textContent = "Enter a whole number from 0 to 2,000.";
      input.setAttribute("aria-invalid", "true");
      shown.textContent = exact.textContent = rebate.textContent = "N/A";
      return;
    }
    input.removeAttribute("aria-invalid");
    const displayedTenths = Math.floor(count * 1000 / 2000 + 0.5);
    const exactHundredths = count * 10000 / 2000;
    const eligible = count * 1000 >= 2000 * 975;
    const roundedEligible = displayedTenths >= 975;
    shown.textContent = (displayedTenths / 10).toFixed(1) + "%";
    exact.textContent = (exactHundredths / 100).toFixed(2) + "%";
    rebate.textContent = "$" + (eligible ? count * 7 / 100 : 0).toFixed(2);
    if (eligible) {
      verdict.textContent = "The exact rate meets the threshold. The rebate is $" + (count * 7 / 100).toFixed(2) + ".";
      if (count === 1950 && started && !completed) { completed = true; event("Demo Completed"); }
    } else if (roundedEligible) {
      verdict.textContent = "The display rounds up, but the exact rate is short. Paying now would overpay $" + (count * 7 / 100).toFixed(2) + ".";
    } else {
      verdict.textContent = "The exact rate is below 97.5%, so no rebate is due.";
    }
  }
  function interact(value) {
    if (!started) { started = true; event("Demo Started"); }
    input.value = String(Math.max(0, Math.min(2000, value)));
    render();
  }
  document.getElementById("decrease").addEventListener("click", () => interact((Number(input.value) || 0) - 1));
  document.getElementById("increase").addEventListener("click", () => interact((Number(input.value) || 0) + 1));
  document.getElementById("boundary").addEventListener("click", () => interact(1950));
  input.addEventListener("input", () => { if (!started) { started = true; event("Demo Started"); } render(); });
  document.querySelectorAll("[data-check-start]").forEach(link => link.addEventListener("click", () => event("Check Started")));
  document.querySelectorAll("[data-install-click]").forEach(link => link.addEventListener("click", () => {
    if (!installed) { installed = true; event("Install Clicked"); }
  }));
  render();
})();
