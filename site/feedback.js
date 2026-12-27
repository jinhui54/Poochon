(() => {
  "use strict";
  const el = id => document.getElementById(id);
  let zh = false;
  const tr = (en, cn) => zh ? cn : en;

  // Each option is [English, Chinese]. An unanswered question is reported as skipped.
  const questions = [
    [["Did installation work?", "安装成功了吗？"],
      [["Yes", "成功"], ["No", "没成功"], ["Installed, but can’t find Poochon", "装好了，但找不到 Poochon"], ["Already installed", "之前已安装"], ["Did not try", "没试安装"]]],
    [["Did you get a QA result?", "拿到验收结论了吗？"],
      [["Yes, pass", "通过"], ["Yes, fail", "未通过"], ["Partial only", "只有部分结果"], ["Blocked / no result", "受阻或没有结论"], ["Did not run", "还没运行"]]],
    [["Did it uncover a problem you didn’t know about?", "发现了原来不知道的问题吗？"],
      [["Yes", "有"], ["No", "没有"], ["Not sure", "不确定"], ["Did not run", "还没运行"]]],
    [["Was it too slow or too costly?", "觉得慢或耗费的额度太多吗？"],
      [["Neither", "都能接受"], ["Too slow", "太慢"], ["Too costly", "费用或额度太高"], ["Both", "两者都有"], ["Not sure", "不确定"]]],
    [["Would you use it on your next task?", "下一个任务还会用吗？"],
      [["Yes", "会"], ["Maybe", "可能会"], ["No", "不会"], ["Undecided", "还没决定"]]]
  ];

  // Versions name the published releases. The user confirms which one they have.
  const codexVersion = "P04.15";
  let claudeVersion = "";
  const hosts = () => [
    ["claude-mac", "Claude Code", "macOS", claudeVersion],
    // Linux public installation was verified for this version only.
    ["claude-linux", "Claude Code", "Linux", "0.11.1"],
    ["codex", "Codex", "macOS", codexVersion],
    ["other"]
  ];
  const hostLabel = ([, name, os, version]) => name
    ? [name, version, os].filter(Boolean).join(" · ")
    : tr("Other / not sure", "其他或不确定");

  const picked = {};
  function group(name, legendText, options) {
    const field = document.createElement("fieldset");
    const legend = document.createElement("legend");
    const choices = document.createElement("div");
    field.className = "question";
    choices.className = "choices";
    legend.textContent = legendText;
    for (const [value, text] of options) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      const span = document.createElement("span");
      label.className = "choice";
      input.type = "radio";
      input.name = name;
      input.value = value;
      input.checked = picked[name] === value;
      span.textContent = text;
      input.addEventListener("change", () => { picked[name] = value; render(); });
      // Choosing the same answer again clears it, so every question stays optional.
      const clear = () => { input.checked = false; delete picked[name]; render(); };
      let wasPicked = false;
      input.addEventListener("pointerdown", () => { wasPicked = input.checked; });
      input.addEventListener("click", () => { if (wasPicked) clear(); wasPicked = false; });
      input.addEventListener("keydown", event => {
        if (event.key === " " && input.checked) { event.preventDefault(); clear(); }
      });
      label.append(input, span);
      choices.append(label);
    }
    field.append(legend, choices);
    return field;
  }

  function drawQuestions() {
    el("questions").replaceChildren(
      group("host", tr("Which tool did you use?", "您用的是哪个工具？"), hosts().map(host => [host[0], hostLabel(host)])),
      ...questions.map(([question, options], i) =>
        group("q" + i, (i + 1) + ". " + tr(...question), options.map((option, j) => [String(j), tr(...option)]))));
  }

  function render() {
    const [, name, os, version] = hosts().find(([key]) => key === picked.host) || [];
    const unknown = tr("Not specified", "未指定");
    const environment = name ? name + " / " + os : unknown;
    const release = version || unknown;
    const title = tr("[QA] First check feedback", "[QA] 首次验收反馈");
    const expected = tr("Install Poochon and get a QA result for a small change.", "安装 Poochon，针对一项小改动获得验收结论。");
    const answers = questions.map(([question, options], i) => {
      const option = options[picked["q" + i]];
      return (i + 1) + ". " + tr(...question) + " " + (option ? tr(...option) : tr("Skipped", "跳过"));
    });
    const prompt = tr("Where did you get stuck, or what would you most like to improve? (Optional. Please do not paste source code or logs):",
      "卡在哪一步，或最想改进什么（选填，请勿粘贴源码或日志）：");
    const lines = [...answers, "", prompt];

    const url = new URL("https://github.com/jinhui54/Poochon/issues/new");
    url.search = new URLSearchParams({template: "qa-experience.yml", title, version: release, host: environment, expected, actual: lines.join("\n")});
    el("open-issue").href = url.href;
    const info = [tr("Version: ", "版本：") + release, tr("Host: ", "使用环境：") + environment, expected, ""];
    el("open-mail").href = "mailto:Jarvis@lynxworks.ai?subject=" + encodeURIComponent(title)
      + "&body=" + encodeURIComponent([...info, ...lines].join("\r\n"));

    // Click times stay in the local copy and are never added to either link.
    const times = el("times").checked ? [...(window.poochonLocalTimes?.lines() || []), ""] : [];
    el("card").value = [...times, ...info, ...lines].join("\n");
    el("save").href = "data:text/plain;charset=utf-8," + encodeURIComponent(el("card").value);
    el("status").textContent = "";
  }

  function translate() {
    document.documentElement.lang = tr("en", "zh-CN");
    for (const node of document.querySelectorAll("[data-zh]")) {
      node.dataset.en ??= node.textContent;
      node.textContent = tr(node.dataset.en, node.dataset.zh);
    }
    el("lang").textContent = tr("中文", "English");
    el("lang").lang = tr("zh-CN", "en");
    el("card").setAttribute("aria-label", tr("Feedback draft", "反馈草稿"));
    drawQuestions();
    render();
  }

  el("lang").addEventListener("click", () => { zh = !zh; translate(); });
  el("times").addEventListener("change", render);
  el("clear").addEventListener("click", () => {
    window.poochonLocalTimes?.clear();
    render();
    el("clear").textContent = tr("Cleared", "已清除");
  });
  el("copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(el("card").value);
      el("status").textContent = tr("Copied. Nothing has been sent.", "已复制，尚未发送。");
    } catch {
      el("card").select();
      el("status").textContent = tr("Text selected. Copy it with your device’s copy command.", "文本已选中，请用设备的复制命令复制。");
    }
  });
  for (const id of ["open-issue", "open-mail"]) el(id).addEventListener("click", () => {
    el("status").textContent = tr("Review and submit the draft yourself. This page cannot confirm delivery.",
      "请核对草稿并自行提交，本页无法确认送达。");
  });

  translate();
  for (const id of ["form", "lang", "clear"]) el(id).hidden = false;

  if (location.protocol === "https:" || location.protocol === "http:") {
    fetch("./agent.json", {credentials: "omit", referrerPolicy: "no-referrer", mode: "same-origin", cache: "no-cache"})
      .then(response => response.ok ? response.json() : null)
      .then(data => {
        const version = data?.name === "Poochon" && data.distribution?.claudeCode?.version;
        if (!/^\d+\.\d+\.\d+$/.test(version)) return;
        claudeVersion = version;
        drawQuestions();
        render();
      }).catch(() => { /* The form still works without the version number. */ });
  }
})();
