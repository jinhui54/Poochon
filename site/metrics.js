(() => {
  "use strict";
  const firstKey = "poochon.preview.first.v2";
  const consentKey = "poochon.web.metrics.consent.v1";
  const identityKey = "poochon.web.metrics.id.v1";
  const names = ["Landing Viewed", "Demo Started", "Demo Completed", "Check Started", "Install Clicked"];
  const events = {"Landing Viewed":"landing_viewed", "Demo Started":"demo_started", "Demo Completed":"demo_completed", "Install Clicked":"install_clicked"};
  const hosts = new Set(["poochon.lynxworks.ai", "poochon-web.vercel.app"]);
  const channels = new Set(["reddit", "x", "cn", "directory"]);
  const source = new URLSearchParams(location.search).get("src");
  const channel = channels.has(source) ? source : "unknown";
  const blocked = () => navigator.globalPrivacyControl === true || navigator.doNotTrack === "1" || window.doNotTrack === "1";
  // Carry only the coarse tag to our consent page. Never forward a raw query.
  if (channel !== "unknown" && !blocked()) {
    for (const link of document.querySelectorAll("a[href]")) {
      if (link.origin === location.origin && link.pathname === "/access.html" && !link.search) {
        link.search = "?src=" + channel;
      }
    }
  }
  const hex = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join("");
  const load = () => {
    const safe = {};
    try {
      const data = JSON.parse(localStorage.getItem(firstKey));
      for (const name of names) if (data && Number.isSafeInteger(data[name]) && data[name] > 0 && data[name] <= Date.now()) safe[name] = data[name];
    } catch (_) {}
    return safe;
  };
  const trail = load();
  const sentThisPage = new Set();
  const enabled = () => {
    try { return localStorage.getItem(consentKey) === "on" && !blocked(); } catch (_) { return false; }
  };
  const send = name => {
    if (!enabled() || !hosts.has(location.hostname) || location.protocol !== "https:" || !events[name] || sentThisPage.has(name)) return;
    try {
      let install = localStorage.getItem(identityKey);
      if (!/^[0-9a-f]{32}$/.test(install || "")) { install = hex(); localStorage.setItem(identityKey, install); }
      const body = {v:1, install, event:events[name], id:hex(), mission:"", request:"", error:"", build:"preview3", durationMs:null, channel};
      sentThisPage.add(name);
      fetch("https://poochon-qi-r22.onrender.com/v1/usage/web", {
        method:"POST", mode:"cors", credentials:"omit", referrerPolicy:"no-referrer", keepalive:true,
        headers:{"content-type":"application/json"}, body:JSON.stringify(body)
      }).catch(() => {});
    } catch (_) { /* Optional metrics never interrupt the page. */ }
  };
  window.poochonEvent = name => {
    if (!names.includes(name)) return;
    if (!trail[name]) {
      trail[name] = Date.now();
      try { localStorage.setItem(firstKey, JSON.stringify(trail)); } catch (_) {}
    }
    send(name);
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
  const control = el("web-metrics-toggle");
  const metricsStatus = el("web-metrics-status");
  if (control && metricsStatus) {
    let shownOn = false;
    let pressedOff = false;
    const refresh = () => {
      shownOn = enabled();
      control.disabled = blocked();
      control.textContent = shownOn ? "Turn off optional website statistics" : "Turn on optional website statistics";
      metricsStatus.textContent = blocked() ? "Website statistics are disabled by your browser privacy preference." : shownOn ? "On for this browser. Turning off deletes its random website ID." : "Off. Website use remains available.";
    };
    // Turning off in another tab must not turn a second opt-out into an opt-in.
    window.addEventListener("storage", refresh);
    window.addEventListener("pageshow", refresh);
    control.addEventListener("pointerdown", () => { pressedOff = shownOn; });
    control.addEventListener("keydown", e => {
      if (e.key === " " || e.key === "Enter") pressedOff = shownOn;
    });
    control.addEventListener("click", () => {
      if (blocked()) return;
      const optOut = pressedOff || shownOn;
      pressedOff = false;
      try {
        if (optOut) { localStorage.removeItem(consentKey); localStorage.removeItem(identityKey); }
        else if (!enabled()) { localStorage.setItem(consentKey, "on"); localStorage.setItem(identityKey, hex()); send("Landing Viewed"); }
      } catch (_) {}
      refresh();
    });
    refresh();
  }
  if (!el("feedback-draft")) return;
  const render = () => {
    const lines = ["Poochon Skill feedback", "My reported step | " + el("stage").value];
    if (el("times").checked) {
      const labels = {"Landing Viewed":"First page view", "Demo Started":"First demo interaction", "Demo Completed":"First demo boundary completion", "Check Started":"First check link click", "Install Clicked":"First kit link click"};
      for (const name of names) lines.push(labels[name] + " | " + (trail[name] ? new Date(trail[name]).toISOString() : "not recorded"));
      lines.push("Link clicks do not confirm installation or activation.");
    }
    el("card").value = lines.join("\n");
    el("status").textContent = "Your draft stays here until you share it.";
    el("save").href = "data:text/plain;charset=utf-8," + encodeURIComponent(el("card").value);
  };
  el("feedback-draft").addEventListener("change", render);
  el("copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(el("card").value); el("status").textContent = "Copied. Share it only if you choose."; }
    catch (_) { el("card").select(); el("status").textContent = "Press ⌘C or Ctrl+C to copy the selected text."; }
  });
  el("clear").addEventListener("click", () => {
    try { localStorage.removeItem(firstKey); } catch (_) {}
    for (const name of names) delete trail[name];
    render();
  });
  render();
})();
