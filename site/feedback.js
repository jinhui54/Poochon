(() => {
  "use strict";
  const ENDPOINT = "https://poochon-qi-r22.onrender.com/v1/feedback";
  const draftKey = "poochon.feedback.draft.v1";
  const trialMarker = "[预约试用 v1]";
  const consentVersion = "v1"; // Bump when the scope or consent copy changes.
  const el = id => document.getElementById(id);
  const form = el("form"), topic = el("topic"), message = el("message"), email = el("email"), send = el("send");
  const setup = el("setup"), consent = el("consent");
  const fields = [setup, message, email, consent];
  const regularTopics = ["problem", "idea", "question", "other"];
  let zh = /^zh\b/i.test(navigator.language || "");
  let sending = false;
  let currentTopic = "problem";
  const isTrial = () => currentTopic === "trial";
  const tr = (en, cn) => zh ? cn : en;
  const whole = text => text.replace(/\p{Surrogate}/gu, "");

  function translate() {
    document.documentElement.lang = tr("en", "zh-CN");
    for (const node of document.querySelectorAll("[data-zh]")) {
      node.dataset.en ??= node.textContent;
      node.textContent = tr(node.dataset.en, node.dataset.zh);
    }
    el("lang").textContent = tr("中文", "English");
    el("lang").lang = tr("zh-CN", "en");
    renderTopic();
  }

  function renderTopic() {
    const trial = isTrial();
    form.classList.toggle("trial-mode", trial);
    for (const item of document.querySelectorAll(".trial, #trial-intro")) item.hidden = !trial;
    for (const id of ["regular-intro", "trial-hint", "regular-label", "regular-email", "feedback-privacy"]) el(id).hidden = trial;
    setup.required = consent.required = email.required = trial;
    message.required = !trial;
    message.maxLength = trial ? 500 : 4000;
    message.rows = trial ? 3 : 6;
    message.placeholder = trial
      ? tr("For example, a discount was ignored during a refund.", "例如，退款时没有按折后价计算。")
      : tr(message.dataset.enPlaceholder, message.dataset.zhPlaceholder);
    send.textContent = trial ? tr("Request a trial", "提交新版试用预约") : tr("Send", "提交");
    for (const field of fields) showError(field.id, "");
    clearFailure();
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

  // Keep ordinary drafts compatible. Do not persist trial details or consent.
  function saveDraft() {
    if (isTrial()) return;
    try { sessionStorage.setItem(draftKey, JSON.stringify([currentTopic, message.value, email.value])); } catch { /* Optional. */ }
  }
  function clearDraft() {
    try { sessionStorage.removeItem(draftKey); } catch { /* Optional. */ }
  }
  function restoreDraft() {
    form.reset();
    try {
      const [savedTopic, savedMessage, savedEmail] = JSON.parse(sessionStorage.getItem(draftKey));
      if (!regularTopics.includes(savedTopic) || typeof savedMessage !== "string" || typeof savedEmail !== "string") return;
      currentTopic = topic.value = savedTopic;
      message.value = savedMessage;
      email.value = savedEmail;
    } catch { /* No draft. */ }
  }

  topic.addEventListener("change", () => {
    const crossing = isTrial() !== (topic.value === "trial");
    if (crossing) {
      if ((message.value || email.value || setup.value || consent.checked) &&
          !window.confirm(tr("Switching between feedback and a trial request clears this form. Discard your entries and switch?",
            "切换普通反馈和新版试用预约会清空已填内容。确定清空并切换吗？"))) {
        topic.value = currentTopic;
        return;
      }
      message.value = email.value = setup.value = "";
      consent.checked = false;
      clearDraft();
    }
    currentTopic = topic.value;
    renderTopic();
    if (!crossing) saveDraft();
  });

  function validate() {
    const note = whole(message.value).trim();
    const address = email.value.trim();
    const trial = isTrial();
    let noteError = "";
    if (!trial && !note) noteError = tr("Write a few words first.", "请先写几句话。");
    else if (note.includes(trialMarker) || note.includes("contact-consent=")) noteError = tr("Remove the reserved trial marker from your text.", "请移除正文中的预约专用标记。");
    else if (message.value.length > message.maxLength || note.includes("\0"))
      noteError = tr("Check your text and its length.", "请检查文字和长度。");
    showError("message", noteError);
    showError("setup", trial && !["yes", "no", "unsure"].includes(setup.value)
      ? tr("Select your setup, or choose Not sure.", "请选择使用环境，也可以选择不确定。") : "");
    const validEmail = email.validity.valid && address.length <= 254 &&
      /^[^\s@<>,;:"]{1,64}@[^\s@<>,;:"]{1,180}\.[^\s@<>,;:".]{2,24}$/.test(address);
    showError("email", (validEmail || (!trial && !address)) ? "" : trial
      ? tr("Enter a valid email for this request.", "请填写有效的联系邮箱。")
      : tr("Check this email address, or leave it empty.", "请检查邮箱地址，也可以留空。"));
    showError("consent", trial && !consent.checked
      ? tr("Confirm permission to reply before requesting a trial.", "提交预约前，请先同意本次邮件联系。") : "");
    const wrong = fields.find(field => field.getAttribute("aria-invalid") === "true");
    if (wrong) wrong.focus();
    return !wrong;
  }

  // Keep the existing v1 wire format. A prefix alone is never proof of permission.
  function submissionText() {
    const note = whole(message.value).trim();
    if (!isTrial()) return note;
    return [trialMarker, "setup=" + setup.value, "contact-consent=" + consentVersion,
      ...(note ? ["note=" + JSON.stringify(note)] : [])].join("\n");
  }

  function clearFailure() {
    el("failure").hidden = true;
    el("mail").removeAttribute("href");
  }

  function fail(text) {
    el("failure-text").textContent = text;
    el("copy").textContent = tr("copy your message", "复制内容");
    el("failure").hidden = false;
    const full = submissionText().replace(/\r?\n/g, "\r\n");
    const start = full.length <= 1500 ? full
      : full.slice(0, 1500) + tr("\r\n[Cut here. Please copy the full message from the page.]", "\r\n[后面的内容放不下，请从网页复制全文。]");
    el("mail").href = "mailto:Jarvis@lynxworks.ai?subject=" + encodeURIComponent("[Poochon] " + topic.selectedOptions[0].text)
      + "&body=" + encodeURIComponent(whole(start));
  }

  form.addEventListener("input", event => {
    // A select's input fires before change. Never save an unconfirmed transition.
    if (!fields.includes(event.target)) return;
    clearFailure();
    showError(event.target.id, "");
    updateCount();
    saveDraft();
  });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (sending || topic.value !== currentTopic || !validate()) return;
    const trial = isTrial();
    const address = email.value.trim();
    const body = JSON.stringify({v: 1, topic: trial ? "other" : currentTopic, message: submissionText(), email: address,
      language: tr("en", "zh")});
    sending = true;
    clearFailure();
    const controls = [send, topic, ...fields, el("lang")];
    for (const field of controls) field.disabled = true;
    send.textContent = tr("Sending…", "正在提交…");
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 20000);
    let status = 0;
    try {
      if (location.protocol === "https:") {
        status = (await fetch(ENDPOINT, {method: "POST", mode: "cors", credentials: "omit", referrerPolicy: "no-referrer",
          headers: {"content-type": "application/json"}, body, signal: stop.signal})).status;
      }
    } catch { /* Offline, blocked or timed out. */ }
    clearTimeout(timer);
    sending = false;
    for (const field of controls) field.disabled = false;
    renderTopic();
    if (status === 204) {
      clearDraft();
      form.reset();
      currentTopic = topic.value;
      updateCount();
      form.hidden = true;
      el("done-text").textContent = trial
        ? tr("Your request was received. This does not confirm access to the next version.", "已收到预约申请，尚未确认新版试用资格。")
        : address
          ? tr("If your message needs an answer, we’ll write to " + address + ".", "如果需要回复，我们会写信到 " + address + "。")
          : tr("Your message has been delivered.", "您的留言已送达。");
      el("done").hidden = false;
      el("done").focus();
    } else if (status === 429) {
      fail(tr("Your message was not sent. Too many messages are coming in, and this can last from a minute to a day or longer. Your text is still here. Email is the surest way to reach us.", "留言没有送达。现在留言太多，可能一分钟后恢复，也可能要一天或更久。您写的内容还在，建议改用邮件。"));
    } else if (status === 503) {
      fail(tr("Your message was not sent because the service is busy. Your text is still here. Try again in a minute, or use email.", "服务正忙，留言没有送达。您写的内容还在，请过一分钟再试，或改用邮件。"));
    } else if (status >= 400 && status < 500) {
      fail(tr("Your message was not sent. Your text is still here. Please use email instead.", "留言没有送达。您写的内容还在，请改用邮件。"));
    } else {
      fail(tr("We couldn’t confirm that your message arrived, so please assume it didn’t. Your text is still here. Try again, or use email.", "没能确认留言是否送达，请先当作没有送达。您写的内容还在，可以再试一次，或改用邮件。"));
    }
  });

  el("again").addEventListener("click", () => {
    el("done").hidden = true;
    form.hidden = false;
    renderTopic();
    message.focus();
  });
  el("copy").addEventListener("click", async () => {
    if (el("failure").hidden || !validate()) return;
    try {
      await navigator.clipboard.writeText(submissionText());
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
