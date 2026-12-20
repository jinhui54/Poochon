(() => {
  "use strict";
  const key = "poochon.preview.first.v2";
  const names = ["Landing Viewed","Demo Started","Demo Completed","Check Started","Install Clicked"];
  const load = () => {
    const safe = {};
    try {
      const data = JSON.parse(localStorage.getItem(key));
      for (const name of names) {
        if (data && Number.isSafeInteger(data[name]) && data[name] > 0 && data[name] <= Date.now()) safe[name] = data[name];
      }
    } catch (_) {}
    return safe;
  };
  const trail = load();
  window.poochonEvent = name => {
    if (!names.includes(name) || trail[name]) return;
    trail[name] = load()[name] || Date.now();
    try { localStorage.setItem(key, JSON.stringify(trail)); } catch (_) {}
  };
  window.poochonEvent("Landing Viewed");
  document.addEventListener("click", e => {
    const link = e.target.closest?.("a[href]");
    if (!link || link.origin !== location.origin) return;
    if (link.hash === "#install") window.poochonEvent("Check Started");
    if (link.hasAttribute("download") && /\/poochon-(kit\.zip|install\.py|preview\.zip)$/.test(link.pathname)) {
      window.poochonEvent("Check Started");
      window.poochonEvent("Install Clicked");
    }
  }, {capture:true});
  const el = id => document.getElementById(id);
  if (!el("feedback-draft")) return;
  const render = () => {
    const lines = ["Poochon Skill feedback", "My reported step | " + el("stage").value];
    if(el("times").checked) {
      const labels = {
        "Landing Viewed": "First page view",
        "Demo Started": "First demo interaction",
        "Demo Completed": "First demo boundary completion",
        "Check Started": "First check link click",
        "Install Clicked": "First kit link click"
      };
      for(const name of names) lines.push(labels[name] + " | " + (trail[name]? new Date(trail[name]).toISOString() : "not recorded"));
      lines.push("Link clicks do not confirm installation or activation.");
    }
    el("card").value = lines.join("\n");
    el("status").textContent = "Your draft stays here until you share it.";
    el("save").href = "data:text/plain;charset=utf-8," + encodeURIComponent(el("card").value);
  };
  el("feedback-draft").addEventListener("change",render);
  el("copy").addEventListener("click",async () => {
    try {await navigator.clipboard.writeText(el("card").value); el("status").textContent = "Copied. Share it only if you choose."; }
    catch (_) {el("card").select(); el("status").textContent="Press ⌘C or Ctrl+C to copy the selected text.";}
  });
  el("clear").addEventListener("click",()=>{
    try {localStorage.removeItem(key);} catch (_) {}
    for (const name of names) delete trail[name];
    render();
  });
  render();
})();
