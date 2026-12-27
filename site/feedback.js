(() => {
  "use strict";
  const ENDPOINT = "https://poochon-qi-r22.onrender.com/v1/feedback";
  const draftKey = "poochon.feedback.draft.v1";
  const el = id => document.getElementById(id);
  const form = el("form"), topic = el("topic"), message = el("message"), email = el("email"), send = el("send");
  const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join("");
  let zh = /^zh\b/i.test(navigator.language || "");
  let sending = false;
  // A retry of the same words reuses this ID, so a lost reply cannot create a second copy.
  let id = newId();
  const tr = (en, cn) => zh ? cn : en;

  function translate() {
    document.documentElement.lang = tr("en", "zh-CN");
    for (const node of document.querySelectorAll("[data-zh]")) {
      node.dataset.en ??= node.textContent;
      node.textContent = tr(node.dataset.en, node.dataset.zh);
    }
    message.dataset.enPlaceholder ??= message.placeholder;
    message.placeholder = tr(message.dataset.enPlaceholder, message.dataset.zhPlaceholder);
    el("lang").textContent = tr("中文", "English");
    el("lang").lang = tr("zh-CN", "en");
    for (const name of ["message", "email"]) showError(name, "");
    el("failure").hidden = true;
    if (sending) send.textContent = tr("Sending…", "正在提交…");
    updateCount();
  }

  function showError(name, text) {
    el(name + "-error").textContent = text;
    el(name + "-error").hidden = !text;
    el(name).setAttribute("aria-invalid", String(Boolean(text)));
  }

  function updateCount() {
    const left = message.maxLength - message.value.length;
    el("count").hidden = left > 300;
    el("count").textContent = tr(left + " characters left", "还可以输入 " + left + " 个字");
  }

  // The unsent text survives a reload of this tab.
  function saveDraft() {
    try { sessionStorage.setItem(draftKey, JSON.stringify([topic.value, message.value, email.value])); } catch { /* Optional. */ }
  }
  function clearDraft() {
    try { sessionStorage.removeItem(draftKey); } catch { /* Optional. */ }
  }
  function restoreDraft() {
    try {
      const [savedTopic, savedMessage, savedEmail] = JSON.parse(sessionStorage.getItem(draftKey));
      if ([...topic.options].some(option => option.value === savedTopic)) topic.value = savedTopic;
      message.value = String(savedMessage);
      email.value = String(savedEmail);
    } catch { /* No draft. */ }
  }

  function validate() {
    showError("message", message.value.trim() ? "" : tr("Write a few words first.", "请先写几句话。"));
    const address = email.value.trim();
    showError("email", !address || (email.validity.valid && /@[^@\s]+\.[^@\s.]{2,}$/.test(address)) ? ""
      : tr("Check this email address, or leave it empty.", "请检查邮箱地址，也可以留空。"));
    const wrong = ["message", "email"].find(name => el(name).getAttribute("aria-invalid") === "true");
    if (wrong) el(wrong).focus();
    return !wrong;
  }

  function fail(text) {
    el("failure-text").textContent = text;
    el("mail").href = "mailto:Jarvis@lynxworks.ai?subject=" + encodeURIComponent("[Poochon] " + topic.selectedOptions[0].text)
      + "&body=" + encodeURIComponent(message.value.trim().replace(/\r?\n/g, "\r\n").slice(0, 1500));
    el("copy").textContent = tr("copy your message", "复制内容");
    el("failure").hidden = false;
  }

  form.addEventListener("input", event => {
    if (event.target.id === "message" || event.target.id === "email") showError(event.target.id, "");
    id = newId();
    updateCount();
    saveDraft();
  });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (sending || !validate()) return;
    const address = email.value.trim();
    const body = JSON.stringify({v: 1, id, topic: topic.value, message: message.value.trim(), email: address,
      language: tr("en", "zh"), website: el("website").value});
    sending = true;
    el("failure").hidden = true;
    for (const field of [send, topic, message, email]) field.disabled = true;
    send.textContent = tr("Sending…", "正在提交…");
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 20000);
    let status = 0;
    try {
      status = (await fetch(ENDPOINT, {method: "POST", mode: "cors", credentials: "omit", referrerPolicy: "no-referrer",
        headers: {"content-type": "application/json"}, body, signal: stop.signal})).status;
    } catch { /* Offline, blocked or timed out. */ }
    clearTimeout(timer);
    sending = false;
    for (const field of [send, topic, message, email]) field.disabled = false;
    send.textContent = tr("Send", "提交");
    if (status === 204) {
      clearDraft();
      form.reset();
      id = newId();
      updateCount();
      form.hidden = true;
      el("done-text").textContent = address
        ? tr("If your message needs an answer, we’ll write to " + address + ".", "如果需要回复，我们会写信到 " + address + "。")
        : tr("Your message has been delivered.", "您的留言已送达。");
      el("done").hidden = false;
      el("done").focus();
    } else if (status === 429) {
      fail(tr("Too many messages are coming in right now. Your text is still here. Try again in a few minutes.", "现在留言太多。您写的内容还在，请过几分钟再试。"));
    } else {
      fail(tr("We couldn’t confirm that your message arrived. Your text is still here, so you can try again.", "没能确认留言是否送达。您写的内容还在，可以再试一次。"));
    }
  });

  el("again").addEventListener("click", () => {
    el("done").hidden = true;
    form.hidden = false;
    message.focus();
  });
  el("copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(message.value);
      el("copy").textContent = tr("copied", "已复制");
    } catch {
      message.focus();
      message.select();
    }
  });
  el("lang").addEventListener("click", () => {
    zh = !zh;
    el("done").hidden || el("again").click();
    translate();
  });

  restoreDraft();
  translate();
  form.noValidate = true;
  for (const name of ["form", "lang"]) el(name).hidden = false;
})();
