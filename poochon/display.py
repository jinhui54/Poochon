"""A local, static reading of a reviewed plan and its saved results. No execution."""
from datetime import datetime
import json
from html import escape
from math import isfinite
import re


def text(value):
    return escape(value) if isinstance(value, str) and value.strip() else "未记录"


def names(values):
    return "、".join(text(v) for v in values) if isinstance(values, list) and values else "未记录"


def numbers(record):
    if (not isinstance(record, dict) or not record
            or any(not isinstance(k, str) or type(n) is not int for k, n in record.items())):
        raise ValueError("报告仅支持已授权的整数测试数据")
    return "，".join(f"{escape(key)} = {n}" for key, n in sorted(record.items()))


def facts(*pairs):
    return "<dl>" + "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in pairs) + "</dl>"


def metric(value, unit=""):
    if type(value) in (int, float) and isfinite(value) and value >= 0:
        return f"{value}{unit}"
    return "未记录"


def calls(design, service_reply=False):
    # The authenticated connection proves delivery only. IDs and model names
    # are not provider attestations, even for apparently complete responses.
    if not service_reply:
        return ('<section><h2>本地模拟或来源未核实</h2>'
                '<p>未独立确认任何模型调用。请求编号不能单独证明调用，'
                '不计入远程贡献、用量或费用。</p></section>')
    blocks = []
    for item in design.get("inference", []):
        if not item.get("providerRequestId"):
            continue
        usage = item.get("usage") or {}
        tokens = metric(usage.get("input_tokens")) + " 输入 / " + metric(usage.get("output_tokens")) + " 输出"
        detail = facts(("风险判断", text(item.get("risk"))), ("选用知识", names(item.get("selected"))),
                       ("声明的 Token", tokens), ("声明的耗时", metric(item.get("latencyMs"), " ms")),
                       ("声明的标准费率估算", metric(item.get("standardRateUSD"), " USD")))
        blocks.append(f'<article><h3>{text(item.get("actualModel"))}</h3>{detail}</article>')
    return ('<section><h2>Remote QI 服务回包 · 模型调用未独立核实</h2>'
            '<p>已核对服务返回的设计。下列模型、用量和费率来自服务声明，无法据此确认实际调用或扣费。</p>'
            + "".join(blocks) + "</section>")


def render(packet, design, runs, *, service_reply=False):
    """Render trusted review records. A plan, missing proof or empty observation cannot show a pass."""
    proposal = design.get("proposal") or {}
    history, comparisons, original, previous, failures = [], [], None, None, []
    version = packet["candidate"]
    heading, tone = "等待独立验收", "pending"
    detail = "尚无可核对的执行结果。测试建议不代表已经执行。"
    amounts = ""
    for i, run in enumerate(runs, 1):
        target, proof, rows = run["target"], run["proof"], run["rows"]
        version = target["commit"]
        if (not isinstance(rows, list) or len(rows) != 2 or not run.get("reviewedAt")
                or not re.fullmatch(r"[a-f0-9]{64}", proof)
                or not all(re.fullmatch(r"[a-f0-9]{40}", target[k]) for k in ("commit", "tree"))
                or (i == 1 and version != packet["candidate"])):
            raise ValueError("本次复核缺少版本、凭据或完整的两组数据")
        pair = [(row["input"], row["expected"]) for row in rows]
        table, mismatches = [], []
        for j, row in enumerate(rows):
            sample, expected, actual = (numbers(row[k]) for k in ("input", "expected", "actual"))
            match = row["expected"] == row["actual"]
            if not match:
                mismatches.append(j)
            state = '<b>一致</b>' if match else '<b class="fail">有差异</b>'
            measures = [("输入", sample), ("独立预期", expected), ("本轮实测", actual)]
            if previous is not None:
                measures.append(("上轮实测", numbers(previous[j]["actual"])))
            table.append(f'<article><h3>数据 {j+1} · {state}</h3>{facts(*measures)}</article>')
        if original is None:
            original = pair
        if pair != original or pair[0][0] == pair[1][0]:
            raise ValueError("必须保留原对照和变体的不同输入及原独立预期")
        decision = run["decision"]
        if decision not in ("PASS", "FAIL") or (decision == "PASS" and mismatches):
            raise ValueError("复核结论缺失或与实测结果冲突")
        passed = decision == "PASS"
        heading, tone = ("本轮通过", "pass") if passed else ("本轮未通过", "fail")
        detail = f"两个输入中有 {len(mismatches)} 个与独立预期不同。"
        if passed:
            detail = "本轮两组输出均符合独立预期，已测范围内没有剩余确认差异。"
        if failures and passed:
            heading = "原失败项复验通过"
        if not passed:
            failures.append((version, mismatches, rows))
        record = facts(("复核时间", text(run["reviewedAt"])), ("版本", text(version)),
                       ("文件树", text(target["tree"])), ("复核凭据", text(proof)))
        if run.get("source"):
            cited=run["source"]
            record += facts(("调查位置", f"app.py 第 {int(cited['first'])} 至 {int(cited['last'])} 行"),
                            ("代码摘录摘要", text(cited["excerpt"])), ("编码助手的解读", text(cited["answer"])),
                            ("独立预期来源", "本地冻结参考 · "+text(cited["reference"])))
        history.append(f'<section><h2>第 {i} 轮 · <span class="{tone}">{decision}</span></h2>{record}{"".join(table)}</section>')
        comparisons, previous = table, rows
    if runs:
        amounts = (f'<p>1 项测试设计 · 2 个不同输入 · {len(runs)} 轮复核 · {len(runs)*2} 条数据比对</p>'
                   '<small>没有独立的进程运行次数、缺陷根因数或代码覆盖率记录。</small>')
    impact = ""
    if failures:
        prior, indices, samples = failures[-1]
        evidence = "".join(facts((f"数据 {j+1} 预期", numbers(samples[j]["expected"])),
                                  ("失败时实测", numbers(samples[j]["actual"])),
                                  ("当前实测", numbers(previous[j]["actual"]))) for j in indices)
        impact = (f'<section><h2>已记录的失败 · {text(prior[:8])}</h2>{evidence}'
                  f'<p>相关业务风险（设计建议）</p><strong>{text(proposal.get("risk"))}</strong></section>')
    result = (f'<section class="summary"><h2 class="{tone}">{heading} · {text(version[:8])}</h2><p>{detail}</p>'
              f'<p>仅限本地样本。生产行为与未测输入仍待验证，最终接受由项目负责人决定。</p>{amounts}</section>'
              + impact + ('<section><h2>当前版本比对</h2>' + "".join(comparisons) + '</section>' if comparisons else "")
              + '<section><h2>原任务</h2>' + facts(("操作", text(packet.get("action"))),
              ("预期", text(packet.get("expected"))), ("任务编号", text(packet.get("mission")))) + '</section>')
    plan = facts(("服务版本", text(design.get("serviceVersion"))), ("风险", text(proposal.get("risk"))),
                 ("知识引用", names(proposal.get("knowledgeIds"))), ("调查方法", text(proposal.get("investigation"))),
                 ("独立判据建议", text(proposal.get("oracleDesign"))), ("后续建议", text(proposal.get("next"))))
    attribution = ""
    trace = design.get("adviceTrace")
    if trace and (packet.get('v')!=2 or design.get('v')!=2 or any(not row.get('source') for row in runs)):
        raise ValueError("追踪信息与当前协议或取证记录不符")
    if trace:
        scope = "全量参考" if trace["arm"] == "FULL_REFERENCE" else "按任务筛选"
        attribution = facts(("知识范围", f"{scope} · 展示 {len(trace['visible'])} 项，可选 {len(trace['eligible'])} 项"),
                            ("业务机制", text(trace["mechanism"])), ("观察目标", text(proposal["observation"])))
        inputs = [json.loads(proposal[k]) for k in ("variant","control")]
        for use in trace["uses"]:
            field = use["field"]
            attribution += facts(("选择的方法", text(use["id"])), ("设计理由", text(use["why"])),
                                 ("实际对照字段" if runs else "拟对照字段", text(field)+" · "+
                                  str(int(inputs[0][field]))+" 与 "+str(int(inputs[1][field]))))
        proof = ("已核对引用行、两组执行和独立预期。代码解读来自编码助手。" if runs else "尚无运行证据。")
        attribution = ("<section><h2>方法如何进入测试</h2>"+attribution+
                       "<p>"+proof+"尚未单独证明该方法带来额外检出。</p></section>")
    process = (attribution + calls(design, service_reply) + f'<section><h2>测试设计</h2>{plan}</section>' + "".join(history)
               + '<p>本页是同一任务的离线快照，不会自动更新。复核时间不计作开发工时。</p>')
    return _HEAD + f'<div id="outcome">{result}</div><div id="work">{process}</div></main></body></html>'


_PROJECT_STATUSES = {
    "PASS": ("通过", "pass"),
    "FAIL": ("未通过", "fail"),
    "PARTIAL": ("部分通过", "pending"),
    "BLOCKED": ("受阻", "pending"),
    "NOT_VERIFIED": ("未核实", "pending"),
}


def _project_check_cards(checks):
    return "".join(
        f'<article><h3>{text(check["name"])} · '
        f'<span class="{_PROJECT_STATUSES[check["status"]][1]}">{_PROJECT_STATUSES[check["status"]][0]}</span></h3>'
        + facts(("预期", text(check["expected"])), ("实际", text(check["actual"]))) + '</article>'
        for check in checks)


def render_project(task):
    """Render a saved project verdict without deriving or changing its status."""
    if not isinstance(task, dict):
        raise ValueError("项目报告格式无效")
    statuses = _PROJECT_STATUSES
    verdict = task.get("verdict")
    checks = task.get("checks")
    history = task.get("history")
    if verdict not in statuses or not isinstance(checks, list) or not isinstance(history, list):
        raise ValueError("项目结论或记录格式无效")
    fields = ("title", "promise", "problem", "impact", "discovery", "correction",
              "retest", "gaps", "next", "asOf")
    if any(not isinstance(task.get(field), str) for field in fields):
        raise ValueError("项目报告字段必须为文字")
    for check in checks:
        if (not isinstance(check, dict) or check.get("status") not in statuses
                or any(not isinstance(check.get(field), str)
                       for field in ("name", "expected", "actual"))):
            raise ValueError("项目验收项格式无效")
    for event in history:
        if (not isinstance(event, dict) or any(not isinstance(event.get(field), str)
                                              for field in ("label", "detail"))):
            raise ValueError("执行记录格式无效")
    if verdict == "PASS" and (not checks or any(check["status"] != "PASS" for check in checks)):
        raise ValueError("通过结论缺少逐项通过证据")

    mission = task.get("missionVerdict")
    if mission is not None:
        expected_mission = "PARTIAL" if checks and all(
            check["status"] == "PASS" for check in checks) else "FAIL"
        if mission != expected_mission:
            raise ValueError("项目整体结论与逐项证据不符")
    label, tone = statuses[verdict]
    mission_head = ""
    if mission is not None:
        mission_label, mission_tone = statuses[mission]
        covered = "；".join(check["name"] for check in checks if check["status"] == "PASS") or "本次无通过项"
        mission_head = (f'<h2 class="{mission_tone}">Mission整体裁决：{mission_label}</h2>'
                        + facts(("已覆盖的本次检查", text(covered)),
                                ("重要业务风险", text(task["impact"])),
                                ("未知及未验证范围", text(task["gaps"])),
                                ("发布建议", "本报告不足以建议发布。"),
                                ("建议动作", text(task["next"])))
                        + '<p>逐项通过仅适用于下列已选断言；业务义务覆盖尚未证明完整。</p>')
    overview = (f'<section class="summary">{mission_head}<h2 class="{tone}">本次逐项结果：{label} · {text(task["title"])}</h2>'
                if mission is not None else
                f'<section class="summary"><h2 class="{tone}">{label} · {text(task["title"])}</h2>')
    overview = (overview
                + facts(("承诺交付", text(task["promise"])),
                        ("用户遇到的问题", text(task["problem"])),
                        ("业务影响", text(task["impact"])),
                        ("如何发现", text(task["discovery"])),
                        ("修复状态", text(task["correction"])),
                        ("独立复测", text(task["retest"])),
                        ("未测风险", text(task["gaps"])),
                        ("下一步", text(task["next"])),
                        ("记录时间", text(task["asOf"]))) + '</section>')
    check_cards = _project_check_cards(checks)
    results = overview + '<section><h2>逐项验收</h2>' + (check_cards or '<p>尚无验收项。</p>') + '</section>'
    events = "".join(f'<article><h3>{text(event["label"])}</h3><p>{text(event["detail"])}</p></article>'
                     for event in history)
    process = '<section><h2>执行记录</h2>' + (events or '<p>尚无执行记录。</p>') + '</section>'
    return _HEAD + f'<div id="outcome">{results}</div><div id="work">{process}</div></main></body></html>'


def render_project_coverage(base, coverage, *, mission, target, base_name, base_sha256):
    """Display the validated current coverage alongside its immutable base review."""
    mission_label, mission_tone = _PROJECT_STATUSES[coverage["missionVerdict"]]
    base_label, base_tone = _PROJECT_STATUSES[coverage["baseVerdict"]]
    base_state = "补充复核时有效" if coverage["baseFresh"] else "至补充复核时已过期，保留为历史"
    unresolved = coverage["unresolved"] or "完整业务覆盖仍待验证。"
    header = (
        f'<section class="summary"><h2 class="{mission_tone}">Mission 整体裁决 · {mission_label}</h2>'
        + facts(("承诺交付", text(base["promise"])), ("业务影响", text(base["impact"])),
                ("剩余未验证范围", text(unresolved)), ("本版复核时间", text(coverage["extensions"][-1]["checkedAt"])),
                ("发布建议", "本报告不足以建议发布。"))
        + f'<p><span class="{base_tone}">原比对 · {base_label}</span> · {base_state}</p></section>'
    )

    obligations = []
    for row in coverage["obligations"]:
        special = {"CONFLICT": ("结论冲突", "fail"), "STALE": ("证据过期，待复核", "pending")}
        status, tone = special[row["status"]] if row["status"] in special else _PROJECT_STATUSES[row["status"]]
        obligations.append(
            f'<article><h3>{text(row["label"])} · <span class="{tone}">{status}</span></h3>'
            + (f'<p>对应原范围条目 · {text(row["gap"])}</p>' if row["gap"] else '') + '</article>'
        )
    coverage_results = '<section><h2>本候选的补充覆盖</h2>' + ''.join(obligations) + '</section>'
    base_results = (
        '<section><h2>原独立比对</h2>'
        + facts(("核验时间", text(base["asOf"])), ("独立判断", text(base["discovery"])),
                ("原范围边界", text(base["gaps"])))
        + _project_check_cards(base["checks"]) + '</section>'
    )
    details = []
    extension_history = []
    for extension in coverage["extensions"]:
        label, tone = _PROJECT_STATUSES[extension["decision"]]
        obligation = extension["obligation"]
        details.append(
            f'<section><h2>{text(obligation["label"])} · <span class="{tone}">{label}</span></h2>'
            + facts(("独立判断", text(extension["review"])), ("适用限制", text(extension["restrictions"])))
            + ('' if extension["fresh"] else '<p>本条证据已过期。以下为历史实测。</p>')
            + _project_check_cards(extension["checks"]) + '</section>'
        )
        plan = extension["plan"]
        extension_history.append(
            f'<article><h3>{text(obligation["label"])} · {label}</h3>'
            + facts(("候选版本", text(extension["target"]["commit"])),
                    ("文件树", text(extension["target"]["tree"])), ("覆盖义务", text(obligation["id"])),
                    ("扩展编号", text(extension["id"])), ("独立复核者", text(extension["reviewer"])),
                    ("复核时间", text(extension["checkedAt"])), ("复核凭据", text(extension["pin"])),
                    ("原结果摘要", text(extension["raw"])), ("独立读回摘要", text(extension["readback"])),
                    ("风险", text(plan["risk"])), ("调查", text(plan["investigation"])),
                    ("对照", text(plan["control"])), ("变体", text(plan["variant"])),
                    ("判据", text(plan["oracleDesign"])), ("建议动作", text(plan["next"]))) + '</article>'
        )
    provenance = (
        '<section><h2>报告来源</h2>'
        + facts(("任务编号", text(mission)), ("当前候选", text(target["commit"])), ("文件树", text(target["tree"])),
                ("原报告", f'<a href="{text(base_name)}">打开原独立比对报告</a>'), ("原报告摘要", text(base_sha256)))
        + '</section>'
    )
    original = ''.join(f'<article><h3>{text(event["label"])}</h3><p>{text(event["detail"])}</p></article>'
                       for event in base["history"])
    outcomes = header + coverage_results + ''.join(details) + base_results
    process = (provenance + '<section><h2>原候选与执行历史</h2>' + original + '</section>'
               + '<section><h2>补充复核记录</h2>' + ''.join(extension_history) + '</section>')
    return _HEAD + f'<div id="outcome">{outcomes}</div><div id="work">{process}</div></main></body></html>'


_HEAD = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Poochon 质量报告</title>
<style>
body{background:#f6f8fb;color:#172d45;font:16px/1.6 system-ui,sans-serif;margin:0;overflow-wrap:anywhere}
main{max-width:860px;margin:auto;padding:24px 16px 52px}h1{font-size:23px}h2{font-size:19px;margin:0}
h3,p{font-size:16px;margin:8px 0}small,p,dt{color:#4d6173}b,.pass{color:#00674b}.fail{color:#a12423}
.pending{color:#814900}section{border:1px solid #dae2ec;background:white;border-radius:12px;padding:18px;margin-top:14px}
.summary{border-left:5px solid #2450ae}article{border-top:1px solid #dde4ec;margin-top:14px;padding-top:4px}
dl{display:grid;grid-template-columns:8em minmax(0,1fr);gap:5px 12px;margin:10px 0}dd{margin:0}
input{position:absolute;clip-path:inset(100%);width:1px;height:1px}label{display:inline-block;cursor:pointer;
padding:10px 16px;font-weight:600;border-bottom:3px solid transparent}
input:checked+label{color:#184797;border-color:currentColor}input:focus-visible+label{outline:2px solid #2450ae}
@media screen{#results:checked~#work,#process:checked~#outcome{display:none}}
@media(max-width:550px){main{padding:10px 12px}section{padding:14px}dl{grid-template-columns:100%;gap:0}dt{margin-top:6px}}
</style></head><body><main><h1>Poochon 质量报告</h1>
<input type="radio" name="page" id="results" checked><label for="results">测试结果</label>
<input type="radio" name="page" id="process"><label for="process">执行过程</label>"""


_QUALITY_STATES = {
    **_PROJECT_STATUSES,
    "OPEN": ("待业务验收", "pending"),
    "ACCEPTED": ("业务已验收", "pass"),
    "CONFLICT": ("证据冲突", "fail"),
    "STALE": ("证据已过期", "pending"),
    "INDEPENDENT_COMPARISON": ("独立比对已记录", "pending"),
    "HISTORICAL_ONLY": ("仅历史记录", "pending"),
    "REVIEW_OUTDATED": ("复核已过期", "pending"),
    "AWAITING_EVIDENCE": ("等待执行证据", "pending"),
    "DESIGN_RECEIVED": ("测试设计已收到", "pending"),
    "ADVISORY_STRATEGY_RECEIVED": ("专业策略建议已收到", "pending"),
    "LOCAL_HANDOFF": ("已在本地交接", "pending"),
    "AWAITING_LOCAL_DESIGN": ("等待本地独立设计", "pending"),
    "INPUT_CHANGED": ("原始输入已变化", "pending"),
    "EVIDENCE_UNAVAILABLE": ("证据不可用", "pending"),
    "REVIEWER_CONTINUATION_BLOCKED": ("独立复核接续受阻", "pending"),
    "REMOTE_UNAVAILABLE": ("远程设计不可用", "pending"),
    "RESPONSE_UNKNOWN": ("服务回执未确认", "pending"),
    "BUDGET_GUARD_TRIGGERED": ("远程服务预算保护已触发", "pending"),
    "ABUSE_DETECTED": ("远程服务请求频率受限", "pending"),
    "SERVICE_BUSY": ("远程服务繁忙", "pending"),
    "REMOTE_QI_NOT_STARTED": ("远程设计未开始", "pending"),
    "REMOTE_QI_RESERVED": ("远程请求已预留，结果待确认", "pending"),
    "REMOTE_QI_UNKNOWN": ("远程服务未确认结果", "pending"),
    "REMOTE_QI_FAILED": ("远程设计失败", "pending"),
    "REMOTE_QI_TIMEOUT": ("远程设计超时", "pending"),
    "RETEST_REQUIRED": ("当前候选待复验", "pending"),
    "EXECUTION_FAILED": ("执行中断", "fail"),
    "REVIEWER_SUPERSEDED": ("已接续独立复核", "pending"),
    "ADMITTED": ("证据已纳入", "pass"),
    "EXPIRED": ("证据已过期", "pending"),
    "INVALIDATED": ("证据已失效", "pending"),
    "HISTORICAL": ("历史证据", "pending"),
    "APPLICABLE": ("适用", "pass"),
    "NOT_APPLICABLE": ("不适用", "pending"),
    "UNKNOWN": ("未知", "pending"),
    "MET": ("已满足", "pass"),
    "BLOCKED": ("受阻", "pending"),
    "DEFERRED": ("已延后", "pending"),
    "NOT_STARTED": ("未开始", "pending"),
    "PARTIALLY_EXECUTED": ("部分执行", "pending"),
    "COMPLETED": ("执行已结束", "pass"),
    "AWAITING_FREEZE": ("等待冻结计划", "pending"),
    "FAILURE_UNRESOLVED": ("原失败待核对", "pending"),
    "NONE": ("无原独立比对", "pending"),
}


def _quality_state(value, *, code=False):
    label, tone = _QUALITY_STATES.get(value, (value, "pending")) if isinstance(value, str) else (None, "pending")
    label = text(label)
    if code and isinstance(value, str) and value in _QUALITY_STATES:
        label += f' <span class="code">{escape(value)}</span>'
    return f'<span class="{tone}">{label}</span>'


def _quality_list(value):
    values = [value] if isinstance(value, str) else value
    if not isinstance(values, list):
        return ""
    items = "".join(f"<li>{escape(item)}</li>" for item in values if isinstance(item, str) and item.strip())
    return f'<ul class="lines">{items}</ul>' if items else ""


def _quality_href(value):
    """Link only to a generated HTML basename or a local artifact selected by the caller."""
    from urllib.parse import unquote, urlsplit

    if not isinstance(value, str) or not value or re.search(r"[\x00-\x20\x7f\\]", value):
        return None
    if re.fullmatch(r"(?:[a-f0-9]{64}|(?:current|quality)[-_][a-z0-9_-]+)\.html", value):
        return value
    if not value.startswith("file:///") or re.search(r"%(?![0-9a-fA-F]{2})|%2f|%5c", value, re.I):
        return None
    try:
        uri = urlsplit(value)
        path = unquote(uri.path, errors="strict")
    except (UnicodeError, ValueError):
        return None
    parts = path[1:].split("/")
    if (uri.netloc or "?" in value or "#" in value or re.search(r"[\x00-\x1f\x7f\\]|%[0-9a-fA-F]{2}", path)
            or any(part in ("", ".", "..") for part in parts)
            or not re.search(r"\.(?:html|jsonl?|ndjson|csv|log|stdout|stderr|txt|md|raw|tap|sha256|png|webp|jpe?g|pdf)$",
                             parts[-1], re.I)):
        return None
    return value


def _quality_links(rows, legacy, *, compact=False, english=False):
    cards = []
    kinds = ({"TEST_PLAN": "Original test plan", "EXECUTION_EVIDENCE": "Original execution evidence", "REFERENCE": "Reference"}
             if english else {"TEST_PLAN": "测试计划原件", "EXECUTION_EVIDENCE": "执行证据原件", "REFERENCE": "参考材料"})
    unavailable = "Link unavailable" if english else "链接不可用"
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            label = text(row.get("label"))
            href = _quality_href(row.get("href")) if row.get("available") is True else None
            title = f'<a href="{escape(href)}">{label}</a>' if href else f'{label} <span class="pending">{unavailable}</span>'
            digest = row.get("sha256")
            kind = row.get("kind")
            meta = [text(kinds.get(kind, kind))] if isinstance(kind, str) and kind.strip() else []
            if isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest):
                meta.append(f'<span class="mono">SHA-256 {digest}</span>')
            detail = f'<small>{" · ".join(meta)}</small>' if meta and not compact else ""
            cards.append(f"<li>{title}{detail}</li>")
    if legacy:
        href = _quality_href(legacy)
        label = "Open the original historical report" if english else "打开原始历史报告"
        title = (f'<a href="{escape(href)}">{label}</a>' if href else
                 f'Original historical report · {unavailable}' if english else "原始历史报告 · 链接不可用")
        cards.append(f"<li>{title}</li>")
    empty = "No local evidence links are available." if english else "暂无可打开的本地证据。"
    return f'<ul class="links{" compact" if compact else ""}">{"".join(cards)}</ul>' if cards else f"<p>{empty}</p>"


def _quality_result_links(artifacts, material, legacy):
    cards = []
    for kind, title in (("TEST_PLAN", "Test plan"), ("EXECUTION_EVIDENCE", "Execution evidence")):
        current = [row for row in artifacts or [] if row.get("kind") == kind]
        prior = [row for row in material or [] if row.get("kind") == kind]
        history = legacy if kind == "EXECUTION_EVIDENCE" else None
        cards.append(f'<article><h3>{title}</h3>'
                     + (_quality_links(current, None, compact=True, english=True) if current else "<p>No official index for this report.</p>")
                     + (('<p class="pending">Supplemental material and historical reports</p>'
                         + _quality_links(prior, history, compact=True, english=True)) if prior or history else "")
                     + "</article>")
    return '<div class="evidence-access">' + "".join(cards) + "</div>"


def _quality_checks(rows, *, english=False):
    if not isinstance(rows, list):
        return ""
    cards = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        expected, actual, rationale = (("Independent expectation", "Measured actual", "Review rationale")
                                       if english else ("独立预期", "本轮实测", "评审理由"))
        detail = [(expected, _quality_value(row.get("expected"))), (actual, _quality_value(row.get("actual")))]
        if row.get("review"):
            detail.append((rationale, text(row["review"])))
        status = (_current_state if english else _quality_state)(row.get("status"))
        cards.append(f'<article><h3>{text(row.get("name"))} · {status}</h3>'
                     f'{facts(*detail)}</article>')
    return "".join(cards)


def _quality_value(value):
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    return text(value)


def _current_label(value):
    if not isinstance(value, str) or not value.strip():
        return "Unknown"
    return escape(value.replace("_", " ").capitalize() if re.fullmatch(r"[A-Z0-9_]+", value) else value)


def _current_state(value, *, code=False):
    tone = _QUALITY_STATES.get(value, (None, "pending"))[1]
    label = {
        "PASS": "Pass", "FAIL": "Fail", "PARTIAL": "Partial", "NOT_VERIFIED": "Not verified",
        "OPEN": "Awaiting business acceptance", "ACCEPTED": "Accepted by the business",
        "COMPLETED": "Execution complete", "INDEPENDENT_COMPARISON": "Independent comparison recorded",
    }.get(value) or _current_label(value)
    if code and value in _QUALITY_STATES:
        label += f' <span class="code">{escape(value)}</span>'
    return f'<span class="{tone}">{label}</span>'


def _current_value(value):
    if value is None:
        return "Unknown"
    return _quality_value(value)


def _current_text(value):
    return escape(value) if isinstance(value, str) and value.strip() else "Unrecorded"


def _current_names(values):
    return ", ".join(_current_text(value) for value in values) if isinstance(values, list) and values else "Unrecorded"


_COMPARISON_BRANCHES = {
    "control": ("Control", "对照"),
    "variant": ("Variant", "变体"),
}


def _observation_key(name):
    prefix, separator, suffix = name.partition(" · ")
    if separator:
        for branch, aliases in _COMPARISON_BRANCHES.items():
            if prefix.casefold() == branch or prefix in aliases:
                return branch, suffix
    return None, name


def _observation_label(name):
    branch, key = _observation_key(name)
    label = key.removesuffix("_expected").replace("_", " ").strip()
    label = label[:1].upper() + label[1:] if label else key
    return f"{_COMPARISON_BRANCHES[branch][0]} · {label}" if branch else label


def _current_comparison(view):
    design = view.get("comparisonDesign") or {}
    measured = {}
    for check in view.get("checks") or []:
        branch, name = _observation_key(check["name"])
        if branch and check.get("status") in ("PASS", "FAIL"):
            measured.setdefault(branch, []).append((name, check))
    if not measured:
        return ""
    cards = []
    for branch, aliases in _COMPARISON_BRANCHES.items():
        checks = measured.get(branch)
        if not checks:
            continue
        count = sum(check["status"] == "PASS" for _, check in checks)
        detail = "".join(
            f'<tr><th scope="row">{escape(_observation_label(name))}</th>'
            f'<td>{_current_value(check.get("expected"))}</td><td>{_current_value(check.get("actual"))}</td>'
            f'<td>{("Matched" if check["status"] == "PASS" else "Differed")}</td></tr>'
            for name, check in checks
        )
        scenario = design.get(branch)
        cards.append(
            f'<article><h3>{aliases[0]} case</h3>'
            + (f'<p class="lines">{text(scenario)}</p>' if scenario else '')
            + f'<p>{count} of {len(checks)} recorded observations matched the independent expectation.</p>'
            + _current_assertion_table(detail, "Recorded observations") + '</article>'
        )
    count = sum(len(rows) for rows in measured.values())
    case_word = "case" if len(measured) == 1 else "cases"
    observation_word = "observation" if count == 1 else "observations"
    restrictions = (view.get("execution") or {}).get("restrictions")
    limits = f'<h3>Evidence limits</h3><p class="lines">{text(restrictions)}</p>' if restrictions else ""
    return (f'<section><h2>Independent comparison</h2><p><strong>{len(measured)} executed comparison '
            f'{case_word}</strong> · {count} recorded {observation_word}</p>{"".join(cards)}{limits}</section>')


def _current_result_counts(view, projection):
    declared = projection.get("declaredRequired")
    cases = projection.get("obligations", [])
    required = set(declared or [])
    passed = sum(row.get("id") in required and row.get("status") == "PASS" for row in cases)
    blocked = sum(row.get("id") in required and row.get("status") == "BLOCKED" for row in cases)
    scope = (f"{passed} of {len(required)} passed" + (f" · {blocked} blocked" if blocked else "")
             if declared is not None else "Full scope unconfirmed")
    if declared == []:
        scope = "None declared"
    counts = [("Required cases", scope)]
    states = [state for row in cases for _, _, _, state in _quality_assertions(row)]
    if states:
        measured = sum(state != "NOT_VERIFIED" for state in states)
        counts.append(("Obligation assertions", f'{states.count("PASS")} of {measured} measured passed'
                       if measured else "None measured yet"))
    comparison = [row["status"] for row in view.get("checks") or []
                  if _observation_key(row["name"])[0] and row.get("status") in ("PASS", "FAIL")]
    if comparison:
        counts.append(("Comparison observations", f'{comparison.count("PASS")} of {len(comparison)} matched'))
    findings = {row["id"]: row.get("state") for row in projection.get("findings", [])}
    confirmed = sum(state in ("OPEN", "RESOLVED") for state in findings.values())
    resolved = sum(state == "RESOLVED" for state in findings.values())
    counts.append(("Independent defect findings", f"{confirmed} confirmed · {resolved} resolved" if confirmed else "None confirmed in this record"))
    if any(item.get("decision") == "FAIL" for item in view.get("previous") or []):
        retest = {"PASS": "Current comparison passed", "FAIL": "Current comparison differs"}
        counts.append(("Independent retest", retest.get(view.get("scopedVerdict"), "Pending")))
    return "".join(f'<p><strong>{label}</strong>{value}</p>' for label, value in counts)


def _current_assertion_table(rows, title):
    return (f'<table class="assertions"><caption>{title}</caption><thead><tr>'
            '<th scope="col">Observation</th><th scope="col">Expected</th><th scope="col">Actual</th>'
            '<th scope="col">Result</th></tr></thead><tbody>' + rows + '</tbody></table>') if rows else ""


def _quality_coverage(coverage):
    if not isinstance(coverage, dict) or not coverage:
        return ""
    parts = []
    if "baseVerdict" in coverage:
        label = "Current" if coverage.get("baseFresh") is True else "Historical"
        parts.append(f'<p>Original independent comparison · {_current_state(coverage["baseVerdict"])} · {label}</p>')
    if coverage.get("unresolved"):
        parts.append(f'<p class="lines"><strong>Coverage gap</strong><br>{text(coverage["unresolved"])}</p>')
    obligations = coverage.get("obligations")
    if isinstance(obligations, list):
        for row in obligations:
            if not isinstance(row, dict):
                continue
            parts.append(f'<article><h3>{text(row.get("label"))} · {_current_state(row.get("status"))}</h3>'
                         + (f'<p class="lines">{text(row["gap"])}</p>' if row.get("gap") else "") + "</article>")
    return f'<section><h2>Business obligation coverage</h2>{"".join(parts)}</section>' if parts else ""


def _quality_history(rows, *, attempts=False):
    if not isinstance(rows, list):
        return ""
    cards = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        state = _current_state(row.get("state" if attempts else "decision"), code=True)
        detail = []
        for key, title in (
            ("commit", "Candidate commit"),
            ("challenge", "Challenge"),
            ("retryOf", "Challenge retried"),
            ("reviewerResumes", "Challenge continued"),
        ):
            if row.get(key):
                detail.append((title, _current_text(row[key])))
        failure = row.get("failure")
        if isinstance(failure, dict):
            for key, title in (
                ("kind", "Failure reason"),
                ("startedAt", "Started"),
                ("finishedAt", "Finished"),
                ("review", "Independent review notes"),
            ):
                if failure.get(key):
                    detail.append((title, _current_text(failure[key])))
            if type(failure.get("exitCode")) is int:
                detail.append(("Exit code", str(failure["exitCode"])))
            for role, title in (("receipt", "Receipt digest"), ("stdout", "Stdout digest"), ("stderr", "Stderr digest")):
                source = failure.get(role)
                if isinstance(source, dict) and source.get("sha256"):
                    detail.append((title, _current_text(source["sha256"])))
        cards.append(f'<article><h3>{state}</h3>{facts(*detail)}</article>')
    heading = "Execution attempts" if attempts else "Previous candidates"
    return f'<section><h2>{heading}</h2>{"".join(cards)}</section>' if cards else ""


def _quality_assignment(value):
    if isinstance(value, str):
        return _quality_list(value)
    if not isinstance(value, dict):
        return ""
    details = []
    for key, title in (
        ("risk", "Risk selected for independent review"),
        ("investigation", "Investigation"),
        ("control", "Control"),
        ("variant", "Variant"),
        ("observation", "What to observe"),
        ("oracleDesign", "Independent criteria"),
        ("next", "Plan follow-up"),
        ("reviewer", "Assigned to"),
    ):
        if isinstance(value.get(key), str) and value[key].strip():
            details.append((title, text(value[key])))
    return facts(*details) if details else ""


def _quality_details(entries):
    parts = []
    for label, value in entries:
        items = _quality_list(value)
        if items:
            parts.append(f"<article><h3>{label}</h3>{items}</article>")
    return "".join(parts)


def _quality_next(view, context):
    phase = view.get("status")
    verdict = view.get("verdict")
    if view.get("attachmentGaps") or phase == "INPUT_CHANGED":
        return "Check the missing or changed original inputs. Resume when inputs are restored or the reviewer confirms the scope."
    if phase == "EVIDENCE_UNAVAILABLE":
        return "Check the unavailable evidence originals and review the affected checks. Retain the existing history."
    attempt = view.get("remoteAttempt")
    if attempt and view.get("reviewMode") != "LOCAL_REVIEW":
        fallback = (" Use local independent review in the same mission if it fits the authorized scope."
                    if view.get("localFallbackAvailable") else "")
        if attempt["status"] == "REMOTE_UNAVAILABLE":
            return "Retry remote design in this mission once the service is available." + fallback
        if attempt["outcome"] == "UNKNOWN":
            return "Keep the original attempt. Read back the service receipt when authorized and available." + fallback
        return "Keep the original remote attempt." + fallback
    handoff = view.get("missionHandoff") or {}
    if handoff.get("nextAction"):
        action = handoff["nextAction"]
        token, separator, detail = action.partition(": ")
        if separator and token in _QUALITY_OBLIGATION_LABELS:
            return f'{_current_obligation_label(token)} · {detail}'
        return action
    if phase == "HISTORICAL_ONLY":
        if context.get("businessBlockers"):
            return "Ask the business owner to resolve the recorded blockers, then have the independent reviewer confirm what can be checked."
        return "Retain the historical result. The independent reviewer can confirm what can be tested again."
    if phase in ("DESIGN_RECEIVED", "ADVISORY_STRATEGY_RECEIVED", "INDEPENDENT_COMPARISON",
                 "AWAITING_LOCAL_DESIGN"):
        if verdict == "FAIL":
            return "Review the failure evidence, diagnose the difference, and have the independent reviewer confirm the retest scope."
        if verdict == "PASS":
            return ("Retain the current acceptance record."
                    if view.get("acceptance") == "ACCEPTED" else "Submit the reviewed evidence for business acceptance.")
        scope = view.get("businessObligations") or {}
        rows = scope.get("obligations", [])
        open_required = [row for row in rows if row.get("required") and row.get("status") not in ("PASS", "NOT_APPLICABLE")]
        if any(row.get("reason") == "AWAITING_EVIDENCE" for row in open_required):
            return "Complete the execution and independent review evidence for the frozen required cases."
        if open_required:
            return "Resolve the listed blockers or invalid evidence for required cases, then review the original scope."
        if rows:
            return "Retain the admitted evidence. Have the independent reviewer confirm the remaining required cases and dependencies against the original request."
        if phase == "INDEPENDENT_COMPARISON":
            return "Retain the comparison and have the independent reviewer establish the full business acceptance scope."
        if context.get("businessBlockers"):
            return "Ask the business owner to check whether the listed blockers have cleared. Then have the independent reviewer confirm which checks can run."
        if phase == "ADVISORY_STRATEGY_RECEIVED":
            return ("Have the assigned independent reviewer review the advice and freeze the business cases that can be executed."
                    if view.get("reviewer") else "Assign an independent reviewer to review the advice and freeze the business cases.")
        if phase == "DESIGN_RECEIVED":
            return ("Have the assigned independent reviewer freeze the outstanding checks against the original design."
                    if view.get("reviewer") else "Assign an independent reviewer to check and freeze the design.")
    steps = {
        "LOCAL_HANDOFF": "Assign an independent reviewer to freeze the test scope against the original request.",
        "AWAITING_LOCAL_DESIGN": "Have the assigned independent reviewer freeze the test scope against the original request.",
        "AWAITING_EVIDENCE": "Run the frozen tests and give the output and receipts to the independent reviewer. Keep the failure receipts if execution stops.",
        "REVIEW_OUTDATED": "Update the expired evidence or review and retain the original record.",
        "RETEST_REQUIRED": "Retest the current candidate against the original design.",
        "RESPONSE_UNKNOWN": "Use read-only recovery to find the original design receipt and retain the request.",
        "REMOTE_UNAVAILABLE": "Wait for the design service or have the independent reviewer confirm an authorized local route.",
        "REVIEWER_CONTINUATION_BLOCKED": "Have the original host confirm a reviewer who can continue, and retain the prior review record.",
        "REVIEWER_CONTINUED": "Continue this mission with the new independent reviewer and freeze the outstanding checks.",
    }
    return steps.get(phase, "Confirm the current stage and available evidence.")


def _quality_elapsed(start, finish):
    if isinstance(start, str) and isinstance(finish, str):
        try:
            a, b = (datetime.fromisoformat(value.replace("Z", "+00:00")) for value in (start, finish))
            if a.tzinfo is not None and b.tzinfo is not None and b >= a:
                return f"{(b - a).total_seconds():.3f} seconds"
        except ValueError:
            pass
    return "Unknown"


def _quality_contribution(view, context):
    contributions, timings = [], []
    design = view.get("designReceipt") or {}
    if design:
        remote = design.get("source") == "REMOTE_QI"
        origin = "Remote QI design advice" if remote else "Local independent design"
        if remote:
            for item in view.get("processFacts") or []:
                if item.get("id") == "QI04" and item.get("role") == "PRIVATE_QI":
                    origin += {"HISTORY_REUSED": " (retained local receipt)", "SERVICE_READBACK": " (read back from the service)"}.get(
                        item.get("state"), "")
                    break
        detail = [("Risk", _current_text(design.get("risk"))), ("Suggested criteria" if remote else "Independent criteria", _current_text(design.get("oracle")))]
        if design.get("method"):
            detail.append(("Suggested test method", _current_obligation_label(design["method"])))
        if remote:
            methods = [f'{item["id"]} · {item["why"]}' for item in design.get("uses", [])]
            detail.append(("Methods and purpose", _quality_list(methods) or "Unknown"))
            if "processTiming" not in view:
                timings.append(("Remote design duration (service receipt)", metric(design.get("latencyMs"), " ms")))
        contributions.append(f'<article><h3>{origin}</h3>{facts(*detail)}</article>')
    execution = view.get("execution")
    if execution:
        contributions.append('<article><h3>Original independent comparison</h3><p>The project checks ran in the host. The independent reviewer compared their original observations with the criteria.</p></article>')
        timings.append(("Project execution duration", _quality_elapsed(execution.get("startedAt"), execution.get("finishedAt"))))
    for row in (view.get("businessObligations") or {}).get("obligations", []):
        admitted = _quality_admitted(row)
        if not admitted:
            continue
        receipt = admitted[-1]
        contributions.append(f'<article><h3>{_current_text(row["objective"])}</h3>'
                             f'<p>Independent review · {_current_text(receipt.get("review"))}</p></article>')
        elapsed = _quality_elapsed(receipt.get("frozenAt"), receipt.get("checkedAt"))
        timings.append(("Plan freeze to independent confirmation", f'{_current_text(row["objective"])} · {elapsed}'))
    official_timings = []
    for item in view.get("processTiming") or []:
        label = item.get("label")
        if isinstance(label, str) and label.strip():
            unit = item.get("unit")
            value = metric(item.get("value"), f' {_current_text(unit)}' if unit else "")
            if value != "未记录":
                official_timings.append((_current_text(label), value))
    recorded_labels = {label for label, _ in official_timings}
    timings = official_timings + [(label, value) for label, value in timings if label not in recorded_labels]
    timings += [(label, "Unknown") for label in ("Total mission duration", "Actual cost") if label not in recorded_labels]
    supplied = _quality_details((("Supplemental contribution notes", context.get("contributions")),
                                 ("Supplemental timing", context.get("timing"))))
    return (
        '<section><h2>Quality work and timing</h2>'
        + ("".join(contributions) if contributions else "<p>No official quality work receipt recorded.</p>")
        + facts(*timings)
        + (f'<p>Supplemental notes are outside the admitted evidence.</p>{supplied}'
           + '<details><summary>Sources for supplemental notes</summary>'
           + _quality_links(view.get("links"), None, english=True) + '</details>' if supplied else "")
        + "</section>"
    )


def _quality_original(value, *, english=False):
    label, render_text = ("Original acceptance request", _current_text) if english else ("原始验收请求", text)
    return (f'<section><details><summary>{label}</summary>'
            f'<p class="lines original">{render_text(value)}</p></details></section>')


def _quality_material_originals(view):
    rows = [row for row in view.get("links") or [] if row.get("available") is True and _quality_href(row.get("href"))]
    return ('<details><summary>Open original supplemental material</summary>'
            + _quality_links(rows, None, english=True) + '</details>') if rows else ""


def _quality_historical_context(context, links, legacy):
    context = context or {}
    detail = _quality_details((
        ("Observations at the time", context.get("observed")),
        ("Business blockers at the time", context.get("businessBlockers")),
        ("Product blockers at the time", context.get("productBlockers")),
        ("Unexecuted at the time", context.get("notExecuted")),
        ("Risks recorded at the time", context.get("risks")),
        ("Defect notes", context.get("defects")),
        ("Engineering notes", context.get("engineering")),
        ("Coverage notes", context.get("coverageMetrics")),
        ("Execution environment at the time", context.get("environment")),
        ("Original independent review notes", context.get("originalReview")),
        ("Independent readback notes", context.get("independentReadback")),
        ("Quality work notes", context.get("contributions")),
        ("Timing notes", context.get("timing")),
        ("Capability notes", context.get("qiCapabilities")),
    ))
    if not detail and not links and not legacy:
        return ""
    candidate = (context.get("candidate") or {}).get("commit")
    provenance = [(label, text(value)) for label, value in
                  (("Candidate for these materials", candidate), ("Recorded at", context.get("asOf"))) if value]
    return ('<section><details><summary>Historical supplemental records</summary>'
            '<p>These records reflect their original context. See Test Results for the current scope and next step.</p>'
            + (facts(*provenance) if provenance else "") + detail
            + (_quality_links(links, legacy, english=True) if links or legacy else "") + '</details></section>')


def _quality_findings(projection):
    findings = {row["id"]: row for row in projection.get("findings", [])}
    states = {"RESOLVED": "Resolved on retest", "OPEN": "Open", "REVIEW_REQUIRED": "Awaiting independent review"}
    summary = '<p>The total number of defects is unknown. These counts cover recorded independent findings.</p>'
    summary += facts(("Confirmed defects", str(sum(row.get("state") in ("OPEN", "RESOLVED") for row in findings.values()))),
                     ("Resolved", str(sum(row.get("state") == "RESOLVED" for row in findings.values()))),
                     ("Open", str(sum(row.get("state") == "OPEN" for row in findings.values()))),
                     ("Historical findings awaiting review", str(sum(row.get("state") == "REVIEW_REQUIRED" for row in findings.values()))))
    entries = []
    for row in findings.values():
        candidate = row.get("candidate") or {}
        entries.append(
            f'<article><h3>{_current_text(row.get("id"))} · {_current_text(row.get("title"))}</h3>'
            + facts(("Related case", _current_text(row.get("caseId"))),
                    ("Status", _current_text(states.get(row.get("state")))),
                    ("Cause", _current_text(row.get("cause"))),
                    ("Candidate with the original failure", _current_text(candidate.get("commit"))),
                    ("Independent receipt digest", _current_text(row.get("receipt"))))
            + "</article>"
        )
    return summary + "".join(entries)


def _quality_defects_and_engineering(view, context, projection):
    originals = _quality_material_originals(view)
    defects = _quality_list(context.get("defects")) if originals else ""
    engineering = _quality_list(context.get("engineering")) if originals else ""
    metrics = _quality_list(context.get("coverageMetrics")) if originals else ""
    defects = _quality_findings(projection) + (
        '<details><summary>Supplemental defect notes</summary>' + defects + originals + '</details>' if defects else "")
    engineering = ('<article><h3>Engineering verification</h3>' + engineering + '</article>') if engineering else ''
    coverage = ('<article><h3>Coverage measurements</h3>' + metrics + '</article>' if metrics
                else '<p>Code coverage is unknown.</p>')
    return (f'<section><h2>Defects and retest</h2>{defects}</section>'
            f'<section><h2>Engineering verification and coverage</h2>{engineering}{coverage}{originals if engineering or metrics else ""}</section>')


def _quality_qi_capabilities(view, context):
    labels = ("Requirement interpretation", "Source investigation", "Risk selection", "Test strategy", "Test design and criteria", "Execution and evidence", "Quality decision", "Follow-up decision")
    roles = {"PRIVATE_QI": "Private QI", "REVIEWER": "Independent reviewer", "HOST": "Execution host",
             "PUBLIC_CLIENT": "Poochon client", "FOUNDER": "Founder"}
    states = {"HISTORY_REUSED": "Reused historical record", "SERVICE_READBACK": "Read back the stored service result",
              "RECORDED": "Recorded", "CURRENT": "Current",
              "NOT_RUN": "Not executed", "UNKNOWN": "Unknown"}
    by_id = {}
    for item in view.get("processFacts") or []:
        identifier, role, state, detail = (item.get(key) for key in ("id", "role", "state", "detail"))
        labels_and_detail = " · ".join(text(value) for value in (roles.get(role, role), states.get(state, state), detail) if value)
        if labels_and_detail:
            by_id.setdefault(identifier, []).append(f'<li>{labels_and_detail}</li>')
    details = []
    for index, label in enumerate(labels, 1):
        identifier = f'QI{index:02}'
        entries = by_id.get(identifier)
        value = f'<ul class="lines">{"".join(entries)}</ul>' if entries else "Unrecorded"
        details.append((f'{identifier} · {label}', value))
    originals = _quality_material_originals(view)
    supplementary = _quality_list([
        entry for entry in context.get("qiCapabilities") or []
        if isinstance(entry, str) and re.fullmatch(r"QI0[1-8][\s:：–·-]+.+", entry.strip())
    ]) if originals else ""
    return (f'<section><h2>Quality contributions</h2>{facts(*details)}'
            + (f'<details><summary>Supplemental notes</summary>{supplementary}{originals}</details>' if supplementary else '')
            + '</section>')


_QUALITY_OBLIGATION_LABELS = {
    "AWAITING_EVIDENCE": "等待执行或独立读回证据",
    "ADMITTED_EVIDENCE": "独立证据已正式接纳",
    "ADMITTED_FAILURE": "已保留原失败证据",
    "CONFLICT": "通过证据与保留的失败记录冲突",
    "UNRESOLVED_HISTORICAL_FAILURE": "历史失败尚待独立复核",
    "APPLICABILITY_UNKNOWN": "适用性待确认",
    "AWAITING_FREEZE": "等待独立评审冻结用例",
    "SCOPE_CANDIDATE_CHANGED": "候选已变化，原范围需重新绑定",
    "PRODUCTION_AUTHORITY_UNVERIFIED": "生产执行或独立取证门槛未满足",
    "PREREQUISITES_OPEN": "前置条件待满足",
    "DEPENDENCIES_OPEN": "依赖义务待完成",
    "EVIDENCE_INVALIDATED": "证据发生变化，已撤回当前认可",
    "EVIDENCE_EXPIRED": "证据已过期，待复核",
    "CONTROLLED_COMPARISON": "有对照的比对",
    "STATE_INVARIANT": "状态不变量检查",
    "BUSINESS_JOURNEY": "业务流程验证",
    "CROSS_SURFACE": "跨入口验证",
    "SINGLE_EXECUTION": "执行一次并独立读回",
    "INDEPENDENT_READBACK": "独立读回",
    "INDEPENDENT_RERUN": "独立重跑",
    "SEMANTIC_REVIEW": "语义证据复核",
    "ISOLATED": "隔离环境",
    "PRODUCTION": "生产环境",
    "BUSINESS": "业务依赖",
    "EVIDENCE": "证据依赖",
    "ORDER": "执行顺序",
    "FUNCTION": "功能",
    "INTEGRATION": "集成",
    "API": "API",
    "E2E": "端到端",
    "SEMANTIC": "语义",
    "VISUAL": "界面",
    "PERSISTENCE": "持久化",
    "REQUIRED": "本轮必验",
    "OPTIONAL": "可选",
    "DEFERRED": "已延后",
    "NOT_APPLICABLE": "不适用",
    "REVIEWER": "独立评审",
    "OWNER_AND_REVIEWER": "业务负责人和独立评审",
    "HOST_AND_REVIEWER": "执行方和独立评审",
    "INDEPENDENT_REVIEW": "由独立评审核对",
    "VERIFY_CURRENT_AUTHORITY": "待核验当前执行权限",
    "REPAIR_AND_RETEST": "修复后按原判据复验",
    "RETAIN_CURRENT_RECEIPT": "保留当前范围的有效回执",
    "READ_CURRENT_STATE_BEFORE_EXECUTION": "执行前先读回当前状态",
    "RESOLVE_DEPENDENCIES": "解除所列依赖",
    "FREEZE_CASE": "冻结用例计划",
    "RECOVER_EXISTING_EVIDENCE_FIRST": "先恢复已有证据",
    "CURRENT_COMPARISON_FAILURE": "当前候选的原独立比对保留失败",
    "CURRENT_FAILURE_ORIGINALS_UNAVAILABLE": "当前候选的原失败证据原件不可用",
    "NO_ORIGINAL_COMPARISON": "未登记原独立比对",
    "CURRENT_INDEPENDENT_COMPARISON": "原独立比对仍适用于当前候选",
}


def _quality_obligation_label(value):
    return text(_QUALITY_OBLIGATION_LABELS.get(value, value) if isinstance(value, str) else None)


def _current_obligation_label(value):
    return {
        "AWAITING_EVIDENCE": "Awaiting execution or independent readback evidence",
        "ADMITTED_EVIDENCE": "Independent evidence admitted",
        "ADMITTED_FAILURE": "Original failure evidence retained",
        "CONFLICT": "Passing evidence conflicts with a retained failure",
        "UNRESOLVED_HISTORICAL_FAILURE": "Historical failure awaits independent review",
        "APPLICABILITY_UNKNOWN": "Applicability unconfirmed",
        "AWAITING_FREEZE": "Awaiting independent freeze of the test plan",
        "SCOPE_CANDIDATE_CHANGED": "Scope must be rebound to the changed candidate",
        "PRODUCTION_AUTHORITY_UNVERIFIED": "Production execution or independent evidence authority is unverified",
        "PREREQUISITES_OPEN": "Prerequisites outstanding",
        "DEPENDENCIES_OPEN": "Dependencies outstanding",
        "EVIDENCE_INVALIDATED": "Changed evidence was withdrawn",
        "EVIDENCE_EXPIRED": "Evidence expired and awaits review",
        "INDEPENDENT_READBACK": "Independent readback",
        "REPAIR_AND_RETEST": "Fix and retest against the original criteria",
        "RETAIN_CURRENT_RECEIPT": "Retain the current valid receipt",
        "READ_CURRENT_STATE_BEFORE_EXECUTION": "Read back the current state before execution",
        "RECOVER_EXISTING_EVIDENCE_FIRST": "Recover existing evidence first",
    }.get(value) or _current_label(value)


def _quality_obligation_status(row, *, historical=False):
    if historical:
        return '<p class="pending">历史版本</p>'
    reason = _quality_obligation_label(row.get("reason"))
    blocked = _quality_list(row.get("blockedBy"))
    scope_status = row.get("scopeStatus") or ("REQUIRED" if row.get("required") is True else "OPTIONAL")
    scope = _quality_obligation_label(scope_status)
    status = _quality_state(row.get("status"), code=True)
    if row.get("reason") == "AWAITING_EVIDENCE" and not row.get("receipts"):
        status = '<span class="pending">尚无正式执行记录</span>'
    scope_reason = row.get("scopeReason")
    return (f'<p>{scope} · {status} · {reason}</p>'
            + (f'<p class="lines">{text(scope_reason)}</p>' if scope_reason and scope_reason != row.get("reason") else "")
            + (f'<p>阻断本义务的依赖</p>{blocked}' if blocked else ""))


def _quality_admitted(row):
    pins = row.get("admittedPins", [])
    return [receipt for receipt in row.get("receipts", [])
            if receipt.get("evidenceState") == "ADMITTED"
            and ("admittedPins" not in row or receipt.get("pin") in pins)]


def _quality_assertions(row):
    oracle = (row.get("oracle") or {}) if row.get("challenge") or row.get("planFreeze") else {}
    expected = {}
    for key, prefix in (("control", "对照 · "), ("variant", "变体 · "), ("values", ""), ("claims", "")):
        expected.update((prefix + name, value) for name, value in sorted(oracle.get(key, {}).items()))
    measured = {}
    for receipt in _quality_admitted(row):
        for check in receipt.get("checks", []):
            name = check["name"]
            measured.setdefault(name, []).append(check)
            expected.setdefault(name, check.get("expected"))
    for name, value in expected.items():
        checks = measured.get(name, [])
        outputs = list(dict.fromkeys(_quality_value(check.get("actual")) for check in checks))
        decisions = {check.get("status") for check in checks}
        if {"PASS", "FAIL"} <= decisions:
            status = "CONFLICT"
        elif "FAIL" in decisions:
            status = "FAIL"
        elif decisions == {"PASS"}:
            status = "PASS"
        else:
            status = "NOT_VERIFIED"
        yield name, value, outputs, status


def _quality_assertion_table(row):
    items = []
    for name, expected, values, state in _quality_assertions(row):
        actual = '<br>'.join(values) or "未实测"
        items.append(f'<tr><th scope="row">{text(name)}</th><td>{_quality_value(expected)}</td>'
                     f'<td>{actual}</td><td>{_quality_state(state)}</td></tr>')
    return ('<table class="assertions"><caption>逐项断言</caption><thead><tr>'
            '<th scope="col">断言</th><th scope="col">独立预期</th><th scope="col">有效实测</th>'
            '<th scope="col">裁决</th></tr></thead><tbody>' + "".join(items) + '</tbody></table>') if items else ""


def _quality_scope(projection, *, plan=False):
    rows = projection.get("obligations", [])
    declared = projection.get("declaredRequired")
    recognized = {row["id"] for row in rows if row.get("planFreeze") or row.get("challenge") or (
        "scopeStatus" not in row and row.get("registered") is not False)}
    missing = [item for item in (declared or []) if item not in recognized]
    scope = projection.get("scope") or {}
    extent = "已确认本候选义务的必验清单" if projection.get("openScope") is False else "完整验收范围待确认"
    if plan:
        extent = "已有独立范围记录" if scope or declared is not None else "完整验收范围待确认"
    deferred = [row.get("objective") or row["id"] for row in rows if row.get("scopeStatus") == "DEFERRED"]
    details = [("完整性", extent), ("必验规模", str(len(declared)) if declared is not None else "待确认"),
               ("明确延后", names(deferred) if deferred else "未记录")]
    if scope:
        bound = ("本候选" if scope.get("candidateBound") is True else "早期候选"
                 if scope.get("candidateBound") is False else "见范围原件")
        details.extend((("范围版本", _quality_value(scope.get("revision"))), ("候选绑定", bound),
                        ("范围摘要", text(scope.get("pin"))), ("范围依据", text(scope.get("reason")))))
        if scope.get("legacyDisposition"):
            details.append(("原比对处置", _quality_legacy_disposition(scope)))
    if not plan:
        details.insert(0, ("业务义务裁决", _quality_state(projection.get("verdict"), code=True)))
    return facts(*details) + (
        f'<p>必验清单已列名、尚未登记计划</p>{_quality_list(missing)}' if missing else ""
    )


def _quality_case_heading(row):
    case = row.get("case") or {}
    identifier = case.get("id") or row.get("id")
    label = row.get("objective") or identifier
    return (f'{text(identifier)} · {text(label)}' if identifier and label != identifier else text(label))


def _quality_case_identity(row, *, include_target=False):
    policy, case = (row.get(key) or {} for key in ("evidencePolicy", "case"))
    environment = policy.get("environment") or row.get("environment")
    details = [
        _quality_obligation_label(case.get("type")) if case.get("type") else None,
        f'计划第 {row["revision"]} 版' if type(row.get("revision")) is int and row["revision"] > 0 else None,
        _quality_obligation_label(environment) if environment else None,
    ]
    if include_target and row.get("target", {}).get("commit"):
        details.append(f'候选 <span class="mono">{text(row["target"]["commit"])}</span>')
    detail = " · ".join(item for item in details if item)
    return f'<p class="case-meta">{detail}</p>' if detail else ""


def _current_business_cases(projection):
    rows = projection.get("obligations", [])
    declared = projection.get("declaredRequired")
    if not rows and declared is None:
        return '<section><h2>Acceptance scope</h2><p>Full acceptance scope is unconfirmed.</p></section>'

    required_rows = [row for row in rows if row.get("required") is True]
    counts = [(label, sum(row.get("status") == state for row in rows)) for state, label in (
        ("PASS", "passed"), ("FAIL", "failed"), ("BLOCKED", "blocked"), ("NOT_VERIFIED", "not verified"),
        ("DEFERRED", "deferred"), ("NOT_APPLICABLE", "not applicable"))]
    cases = " · ".join(f"{count} {label}" for label, count in counts if count)
    admitted = sum(bool(_quality_admitted(row)) for row in rows)
    if not any("admittedPins" in row for row in rows):
        admitted = projection.get("admittedCount", admitted)

    scope = projection.get("scope") or {}
    registered = {row["id"] for row in rows if row.get("planFreeze") or row.get("challenge") or (
        "scopeStatus" not in row and row.get("registered") is not False)}
    missing = [item for item in declared or [] if item not in registered]
    pending = [_current_case_title(row) for row in required_rows
               if row.get("status") not in ("PASS", "NOT_APPLICABLE")]
    pending += [item for item in missing if all(row["id"] != item for row in rows)]
    required = len(declared) if declared is not None else "Unconfirmed"
    remaining = _quality_list(pending + missing)
    extent = ("Required scope is recorded for the candidate." if projection.get("openScope") is False
              else "Full acceptance scope is unconfirmed.")
    deferred = _quality_list([_current_case_title(row) for row in rows if row.get("scopeStatus") == "DEFERRED"])
    assertions = [state for row in rows for _, _, _, state in _quality_assertions(row)]
    measured = sum(state != "NOT_VERIFIED" for state in assertions)
    coverage = (
        f'<section><h2>Acceptance scope</h2><p>{extent}</p><div class="coverage">'
        '<article><h3>Business obligations</h3>'
        + facts(("Required cases", str(required)), ("Obligations with admitted evidence", str(admitted)))
        + f'</article><article><h3>Current cases</h3><p>{len(rows)} listed</p><p>{cases or "No case results recorded."}</p></article>'
        + f'<article><h3>Assertions</h3><p>{measured} measured / {len(assertions)} frozen</p>'
        + f'<p>{assertions.count("PASS")} passed · {assertions.count("FAIL")} failed · {assertions.count("CONFLICT")} conflicted</p>'
        + '</article></div>'
        + (f'<h3>Outstanding required cases</h3>{remaining}' if remaining else '')
        + (f'<h3>Required cases without a registered plan</h3>{_quality_list(missing)}' if missing else '')
        + (f'<h3>Explicitly deferred</h3>{deferred}' if deferred else '')
        + (facts(("Scope version", _current_value(scope.get("revision"))),
                 ("Scope rationale", _current_value(scope.get("reason")))) if scope else "")
        + '</section>'
    )
    cards = []
    for row in rows:
        bound = _quality_admitted(row)
        title, objective = (row.get("case") or {}).get("title"), row.get("objective")
        description = f'<p class="lines">{text(objective)}</p>' if title and objective and title != objective else ""
        conclusion = description + _current_case_status(row) + _current_obligation_assertions(row)
        if row.get("scopeStatus") in ("OPTIONAL", "REQUIRED") and not row.get("challenge"):
            conclusion += ('<p>The test plan is frozen. The execution challenge is pending.</p>' if row.get("planFreeze")
                           else '<p>The test plan is awaiting the independent reviewer’s freeze.</p>')
        notes = [r.get("restrictions") for r in bound if r.get("restrictions")]
        if notes:
            conclusion += '<p>Evidence limits</p>' + _quality_list(list(dict.fromkeys(notes)))
        cards.append(f'<article><h3>{escape(_current_case_title(row))}</h3>{_current_case_metadata(row)}{conclusion}</article>')
    detail = ('<section><h2>Current acceptance cases</h2>' + "".join(cards) + '</section>') if cards else ""
    return coverage + detail


def _current_case_title(row):
    case = row.get("case") or {}
    identifier = case.get("id") or row.get("id", "")
    label = case.get("title") or row.get("objective")
    return f"{identifier} · {label}" if label and label != identifier else identifier


def _current_case_metadata(row):
    case = row.get("case") or {}
    policy = row.get("evidencePolicy") or {}
    environment = policy.get("environment") or row.get("environment")
    detail = []
    if case.get("type"):
        detail.append({"E2E": "End-to-end", "API": "API"}.get(case["type"], _current_label(case["type"])))
    if type(row.get("revision")) is int and row["revision"] > 0:
        detail.append(f'Test plan version {row["revision"]}')
    if environment:
        detail.append({"ISOLATED": "Isolated environment", "PRODUCTION": "Production"}.get(
            environment, _current_label(environment)))
    return f'<p class="case-meta">{" · ".join(detail)}</p>' if detail else ""


def _current_case_status(row):
    status = _current_state(row.get("status"), code=True)
    reason = row.get("reason")
    if reason == "AWAITING_EVIDENCE" and not row.get("receipts"):
        status = '<span class="pending">No formal execution evidence yet</span>'
    scope = row.get("scopeStatus") or ("REQUIRED" if row.get("required") is True else "OPTIONAL")
    scope_reason = row.get("scopeReason")
    blocks = _quality_list(row.get("blockedBy"))
    return (f'<p>{_current_label(scope)} · {status} · {_current_obligation_label(reason)}</p>'
            + (f'<p class="lines">{text(scope_reason)}</p>' if scope_reason and scope_reason != reason else "")
            + (f'<p>Blocking dependencies</p>{blocks}' if blocks else ""))


def _current_obligation_assertions(row):
    items = []
    for name, expected, actual, state in _quality_assertions(row):
        actual_text = '<br>'.join(actual) or "Unmeasured"
        items.append(f'<tr><th scope="row">{escape(_observation_label(name))}</th>'
                     f'<td>{_current_value(expected)}</td><td>{actual_text}</td><td>{_current_state(state)}</td></tr>')
    return _current_assertion_table("".join(items), "Assertions")


def _original_phrase(value):
    return value


_CURRENT_CHROME = {
    '义务编号': 'Obligation ID',
    '义务版本': 'Obligation version',
    '是否必验': 'Requirement',
    '必验': 'Required',
    '补充': 'Supplemental',
    '范围状态': 'Scope status',
    '范围依据': 'Scope rationale',
    '风险': 'Risk',
    '适用范围': 'Scope',
    '适用性': 'Applicability',
    '适用性依据': 'Applicability rationale',
    '验证方法': 'Test method',
    '证据类型': 'Evidence type',
    '目标环境': 'Target environment',
    '证据有效期（秒）': 'Evidence validity (seconds)',
    '执行挑战冻结时间': 'Execution challenge frozen at',
    '计划摘要': 'Plan digest',
    '挑战摘要': 'Challenge digest',
    '独立复核者': 'Independent reviewer',
    '源码依据': 'Source file',
    '源码 SHA-256': 'Source SHA-256',
    '源码说明': 'Source note',
    '脚本 SHA-256': 'Script SHA-256',
    '原需求与证据来源': 'Original requirement and evidence sources',
    '证据要求': 'Evidence requirements',
    '前置条件': 'Prerequisites',
    '事项': 'Prerequisite',
    '状态': 'Status',
    '依据': 'Rationale',
    '依赖': 'Dependencies',
    '义务': 'Obligation',
    '类型': 'Type',
    '冻结回执摘要': 'Freeze receipt digest',
    '冻结时间': 'Frozen at',
    '判为失败的条件': 'Failure conditions',
    '判为受阻的条件': 'Blocking conditions',
    '独立计划冻结': 'Independent plan freeze',
    '对照': 'Control',
    '变体': 'Variant',
    '读回值': 'Readback values',
    '语义主张': 'Semantic claims',
    '独立判据': 'Independent criteria',
    '范围记录中的待冻结判据': 'Criteria in scope awaiting freeze',
    '<p>计划判据已冻结，等待执行挑战。</p>': '<p>The test plan is frozen. The execution challenge is pending.</p>',
    '<p>暂无独立冻结的用例计划。</p>': '<p>No independently frozen test plan recorded.</p>',
    '记录的裁决': 'Recorded verdict',
    '执行观测时间': 'Observed at',
    '独立确认时间': 'Independently confirmed at',
    '回执摘要': 'Receipt digest',
    '独立评审': 'Independent review',
    '适用限制': 'Evidence limits',
    '回执候选': 'Receipt candidate',
    '候选提交': 'Candidate commit',
    '文件树': 'Git tree',
    '必验规模': 'Required case count',
    '范围摘要': 'Scope digest',
    '前序范围摘要': 'Previous scope digest',
    '登记时间': 'Registered at',
    '原比对处置': 'Original comparison disposition',
    '变更依据': 'Change rationale',
}


def _current_phrase(value):
    return _CURRENT_CHROME[value]


def _quality_target(target, *, english=False):
    phrase = _current_phrase if english else _original_phrase
    show_text = _current_text if english else text
    return facts((phrase("候选提交"), show_text(target.get("commit"))), (phrase("文件树"), show_text(target.get("tree"))))


def _quality_obligation_plan(row, *, english=False):
    phrase = _current_phrase if english else _original_phrase
    show_text = _current_text if english else text
    show_value = _current_value if english else _quality_value
    show_state = _current_state if english else _quality_state
    show_reason = _current_obligation_label if english else _quality_obligation_label
    policy, applicable, source, script = (row.get(key) or {} for key in ("evidencePolicy", "applicability", "source", "script"))
    frozen = bool(row.get("challenge"))
    plan_freeze = row.get("planFreeze")
    metadata = facts(
        (phrase("义务编号"), show_text(row.get("id"))),
        (phrase("义务版本"), show_value(row.get("revision"))),
        (phrase("是否必验"), phrase("必验") if row.get("required") is True else phrase("补充")),
        (phrase("范围状态"), show_reason(row.get("scopeStatus"))),
        (phrase("范围依据"), show_text(row.get("scopeReason"))),
        (phrase("风险"), show_text(row.get("risk"))),
        (phrase("适用范围"), show_text(row.get("scope"))),
        (phrase("适用性"), show_state(applicable.get("status"))),
        (phrase("适用性依据"), show_text(applicable.get("reason"))),
        (phrase("验证方法"), show_reason(row.get("method"))),
        (phrase("证据类型"), show_reason(policy.get("evidence"))),
        (phrase("目标环境"), show_reason(policy.get("environment") or row.get("environment"))),
        (phrase("证据有效期（秒）"), show_value(policy.get("maxAgeSeconds"))),
        (phrase("执行挑战冻结时间"), show_text(row.get("frozenAt"))),
        (phrase("计划摘要"), show_text(row.get("planDigest"))),
        (phrase("挑战摘要"), show_text(row.get("challenge"))),
        (phrase("独立复核者"), show_text(row.get("reviewer"))),
        (phrase("源码依据"), show_text(source.get("file"))),
        (phrase("源码 SHA-256"), show_text(source.get("sha256"))),
        (phrase("源码说明"), show_text(source.get("answer"))),
        (phrase("脚本 SHA-256"), show_text(script.get("sha256"))),
    )
    groups = [
        (phrase("原需求与证据来源"), _quality_list(row.get("sourceRefs"))),
        (phrase("证据要求"), _quality_list(row.get("evidenceRequirements"))),
        (phrase("前置条件"), "".join(facts((phrase("事项"), show_text(item.get("name"))),
                                  (phrase("状态"), show_state(item.get("status"))),
                                  (phrase("依据"), show_text(item.get("reason")))) for item in row.get("prerequisites", []))),
        (phrase("依赖"), "".join(facts((phrase("义务"), show_text(dep.get("id"))), (phrase("类型"), show_reason(dep.get("kind"))))
                        for dep in row.get("dependencies", []))),
    ]
    if plan_freeze:
        freeze_metadata = facts((phrase("冻结回执摘要"), show_text(plan_freeze.get("pin"))),
                                (phrase("独立复核者"), show_text(plan_freeze.get("reviewer"))),
                                (phrase("冻结时间"), show_text(plan_freeze.get("frozenAt"))))
        conditions = _quality_details(((phrase("判为失败的条件"), plan_freeze.get("failWhen")),
                                       (phrase("判为受阻的条件"), plan_freeze.get("blockWhen"))))
        groups.insert(0, (phrase("独立计划冻结"), freeze_metadata + conditions))
    for key, label in (("control", phrase("对照")), ("variant", phrase("变体")), ("values", phrase("读回值")), ("claims", phrase("语义主张"))):
        values = row.get("oracle", {}).get(key)
        if isinstance(values, dict) and values:
            heading = phrase("独立判据") if frozen or plan_freeze else phrase("范围记录中的待冻结判据")
            groups.append((f"{heading} · {label}", facts(*[(show_text(name), show_value(value)) for name, value in values.items()])))
    detail = "".join(f'<article><h3>{label}</h3>{body}</article>' for label, body in groups if body)
    prefix = "" if frozen else (phrase("<p>计划判据已冻结，等待执行挑战。</p>") if plan_freeze
                                else phrase("<p>暂无独立冻结的用例计划。</p>"))
    return prefix + metadata + detail


def _quality_receipt(receipt, *, historical=False, english=False):
    phrase = _current_phrase if english else _original_phrase
    show_text = _current_text if english else text
    show_value = _current_value if english else _quality_value
    show_state = _current_state if english else _quality_state
    state = receipt.get("evidenceState")
    label = "HISTORICAL" if historical and state == "ADMITTED" else state
    detail = [
        (phrase("记录的裁决"), show_state(receipt.get("decision"), code=True)),
        (phrase("执行观测时间"), show_text(receipt.get("observedAt"))),
        (phrase("独立确认时间"), show_text(receipt.get("checkedAt"))),
        (phrase("独立复核者"), show_text(receipt.get("reviewer"))),
        (phrase("回执摘要"), show_text(receipt.get("pin"))),
        (phrase("独立评审"), show_text(receipt.get("review"))),
        (phrase("适用限制"), show_text(receipt.get("restrictions"))),
    ]
    if receipt.get("candidate"):
        detail.append((phrase("回执候选"), show_text(receipt["candidate"].get("commit"))))
    if receipt.get("revision"):
        detail.append((phrase("义务版本"), show_value(receipt["revision"])))
    if receipt.get("challenge"):
        detail.append((phrase("挑战摘要"), show_text(receipt["challenge"])))
    if english:
        timeline = receipt.get("executionTimeline") or {}
        for key, role in (("primary", "Host execution"), ("readback", "Independent readback or rerun")):
            interval = timeline.get(key)
            if interval:
                started = _current_text(interval.get("startedAt"))
                finished = _current_text(interval.get("finishedAt"))
                detail.append((role, f"{started} to {finished}"))
    originals = _quality_list([source.get("sha256") for source in receipt.get("evidence", [])])
    checks = _quality_checks(receipt.get("checks"), english=english)
    source_label = "Original evidence SHA-256" if english else "证据原件 SHA-256"
    historical_label = "Historical assertions" if english else "历史断言"
    return (f'<article><h3>{show_state(label, code=True)}</h3>{facts(*detail)}'
            + (f'<p>{source_label}</p>{originals}' if originals else "")
            + (f'<p class="pending">{historical_label}</p>{checks}' if historical and checks else checks) + "</article>")


def _quality_obligation_evidence(row, *, historical=False, english=False):
    admitted = _quality_admitted(row) if not historical else []
    contents = [_quality_receipt(receipt, historical=receipt not in admitted, english=english)
                for receipt in row.get("receipts", [])]
    if english:
        status = '<p class="pending">Historical version</p>' if historical else _current_case_status(row)
        return status + ("".join(contents) if contents else "<p>No execution receipts recorded.</p>")
    checks = _quality_assertion_table(row) if not historical else ""
    return (_quality_obligation_status(row, historical=historical) + checks
            + ("".join(contents) if contents else "<p>尚无执行凭据。</p>"))


def _quality_historical_failures(projection):
    current = projection.get("obligations", [])
    previous = projection.get("history", [])
    admitted = {receipt.get("pin") for row in current for receipt in _quality_admitted(row) if receipt.get("pin")}
    cases = {row["id"]: row for row in current}
    seen = set()
    entries = []
    for row in [*previous, *current]:
        for receipt in row.get("receipts", []):
            pin = receipt.get("pin")
            if receipt.get("decision") != "FAIL" or pin and (pin in seen or pin in admitted):
                continue
            if pin:
                seen.add(pin)
            latest = cases.get(row["id"], {})
            outcome = latest.get("status")
            consequence = (_current_state(outcome, code=True) if outcome else '<span class="pending">Retest scope unconfirmed</span>')
            revision = receipt.get("revision", row.get("revision"))
            candidate = receipt.get("candidate") or row.get("target") or {}
            entries.append(
                f'<article><h3>{_quality_case_heading(row)}</h3><p>Historical failure · Current case {consequence}</p>'
                + facts(("Original candidate", text(candidate.get("commit"))), ("Original plan version", _quality_value(revision)),
                        ("Original independent review", text(receipt.get("review")))) + '</article>'
            )
    return f'<section><h2>Retained historical failures</h2>{"".join(entries)}</section>' if entries else ""


def _quality_scope_history(rows, *, english=False):
    phrase = _current_phrase if english else _original_phrase
    show_text = _current_text if english else text
    show_value = _current_value if english else _quality_value
    entries = []
    for row in rows or []:
        metadata = facts((phrase("候选提交"), show_text((row.get("target") or {}).get("commit"))),
                         (phrase("必验规模"), str(len(row.get("declaredRequired") or []))),
                         (phrase("范围摘要"), show_text(row.get("pin"))), (phrase("前序范围摘要"), show_text(row.get("previous"))),
                         (phrase("独立复核者"), show_text(row.get("reviewer"))), (phrase("登记时间"), show_text(row.get("registeredAt"))),
                         (phrase("原比对处置"), _quality_legacy_disposition(row, english=english)), (phrase("变更依据"), show_text(row.get("reason"))))
        obligations = []
        for item in row.get("obligations", []):
            status = item.get("scopeStatus")
            label = _current_label(status) if english else _QUALITY_OBLIGATION_LABELS.get(status, status)
            obligations.append(f'{(item.get("case") or {}).get("id", item.get("id"))} · {label}')
        revision = show_value(row.get("revision"))
        title = f"Scope version {revision}" if english else f"范围第 {revision} 版"
        entries.append(f'<article><h3>{title}</h3>{metadata}{_quality_list(obligations)}</article>')
    heading = "Acceptance scope history" if english else "验收范围履历"
    return f'<section><h2>{heading}</h2>{"".join(entries)}</section>' if entries else ""


def _quality_legacy_disposition(scope, *, english=False):
    value = scope.get("legacyDisposition")
    render_label = _current_obligation_label if english else _quality_obligation_label
    render_text = _current_text if english else text
    if isinstance(value, dict):
        return (render_label(value.get("status")) + ' · ' + render_text(value.get("reason"))
                + _quality_list(value.get("sourceRefs")))
    return render_text(value)


def _quality_handoff(view):
    handoff = view.get("missionHandoff") or {}
    if not handoff:
        return ""
    entries = []
    for task in handoff.get("tasks", []):
        metadata = facts(("Related case", _current_text(task.get("caseId"))), ("Business obligation", _current_text(task.get("obligationId"))),
                         ("Responsible role", _current_obligation_label(task.get("role"))),
                         ("Execution authority", _current_obligation_label(task.get("authority"))),
                         ("Dependencies", _current_names(task.get("dependsOn"))), ("Completion criteria", _current_text(task.get("expected"))),
                         ("Status rationale", _current_obligation_label(task.get("reason"))),
                         ("Recovery action", _current_obligation_label(task.get("recovery"))),
                         ("Execution receipt digests", _current_names(task.get("receiptPins"))))
        candidate = task.get("candidate")
        if isinstance(candidate, dict):
            metadata += _quality_target(candidate, english=True)
        entries.append(f'<article><h3>{_current_text(task.get("id"))} · {_current_state(task.get("phase"))}</h3>{metadata}</article>')
    production = handoff.get("productionAdmission") or {}
    gate = ""
    if production.get("status") == "BLOCKED" and production.get("execute") is False:
        gate = ('<article><h3>Production evidence is blocked</h3><p>Continuation requires authorized single execution, authorized independent readback, '
                'and verifiable original Work and cost records. If the outcome is unknown, read back the original operation first.</p></article>')
    return ('<section><h2>Continuation</h2>'
            + facts(("Continuation state", _current_state(handoff.get("state"))), ("Next step", _current_text(handoff.get("nextAction"))))
            + gate + "".join(entries) + '</section>')


def _quality_reviewer_history(rows):
    entries = []
    for row in rows or []:
        identity = facts(("Previous independent reviewer", _current_text(row.get("from"))), ("Continuing independent reviewer", _current_text(row.get("to"))),
                         ("Candidate", _current_text((row.get("target") or {}).get("commit"))), ("Reason for continuation", _current_text(row.get("reason"))),
                         ("Host witness digest", _current_text(row.get("hostCall"))), ("Continuation receipt digest", _current_text(row.get("pin"))))
        entries.append(f'<article>{identity}</article>')
    return f'<section><h2>Reviewer continuation history</h2>{"".join(entries)}</section>' if entries else ""


def render_obligation_artifact(view, kind):
    """Render a frozen plan or the recorded evidence for the same local Mission."""
    if kind not in ("TEST_PLAN", "EXECUTION_EVIDENCE"):
        raise ValueError("业务义务报告类型无效")
    plan = kind == "TEST_PLAN"
    title = "Poochon 业务义务测试计划" if plan else "Poochon 业务义务执行证据"
    projection = view.get("businessObligations") or {}
    target = projection.get("candidate") or view.get("candidate") or {}
    snapshot = view.get("planSnapshot" if plan else "assuranceSnapshot")
    identity = facts(("任务编号", text(view.get("mission")))) + _quality_target(target)
    if snapshot:
        identity += facts(("快照 SHA-256", text(snapshot)))
    if not plan and view.get("verdict"):
        identity += facts(("当前质量裁决", _quality_state(view["verdict"], code=True)))
    overview = _quality_scope(projection, plan=plan)
    sections = [f'<section class="summary"><h2>当前候选</h2>{overview}{identity}</section>']
    if plan:
        sections.append(_quality_original(view.get("request")))
    for historical, rows in ((False, projection.get("obligations", [])), (True, projection.get("history", []))):
        for row in rows:
            heading = _quality_case_heading(row)
            revision = _quality_case_identity(row, include_target=historical)
            if plan:
                detail = ('<p class="pending">历史版本</p>' if historical else "") + _quality_obligation_plan(row)
                step_list = _quality_list(row.get("steps"))
                if step_list:
                    detail += f'<article><h3>执行步骤</h3>{step_list}</article>'
            else:
                detail = facts(("义务编号", text(row.get("id"))), ("义务版本", _quality_value(row.get("revision"))))
                detail += _quality_obligation_evidence(row, historical=historical)
            sections.append(f'<section><h2>{heading}</h2>{revision}{detail}</section>')
    if not projection.get("obligations") and not projection.get("history"):
        sections.append("<section><h2>业务义务</h2><p>暂无已冻结的业务义务。</p></section>")
    scope_history = _quality_scope_history(projection.get("scopeHistory"))
    if scope_history:
        sections.append(scope_history)
    if not plan and view.get("links"):
        sections.append(f'<section><h2>本地原件</h2>{_quality_links(view["links"], None)}</section>')
    head = _QUALITY_DOCUMENT.replace("Poochon 当前质量报告", title)
    return head + f'<h1>{title}</h1>{"".join(sections)}</main></body></html>'


def _current_release_recommendation(view, scope):
    verdict = view.get("verdict")
    if verdict == "FAIL":
        return "Hold release. Fix the verified discrepancy and retest it against the original criteria."
    if verdict in ("PARTIAL", "BLOCKED"):
        if not scope:
            return "Confirm the full business acceptance scope and obtain the remaining evidence before release."
        return "Hold release acceptance until the outstanding required cases have evidence."
    if verdict != "PASS":
        return "Release readiness is undetermined. Obtain independent evidence for the required behavior."
    if not scope:
        return "The checked comparison passed. Confirm the full business acceptance scope before release."
    if view.get("acceptance") != "ACCEPTED":
        return "Submit the verified scope for business acceptance before release."
    return "Business acceptance is recorded for the verified scope. Follow the authorized release process."


def _current_retest(view):
    if not any(item.get("decision") == "FAIL" for item in view.get("previous") or []):
        return ""
    comparison = view.get("scopedVerdict")
    detail = {
        "PASS": "The current independent comparison passed after an earlier comparison failed.",
        "FAIL": "The current independent comparison still has a discrepancy.",
    }.get(comparison, "An earlier comparison failed. A current retest result is pending.")
    return f'<section><h2>Independent retest</h2><p>{detail}</p></section>'


def _current_comparison_provenance(view):
    execution = view.get("execution") or {}
    design = view.get("comparisonDesign") or {}
    fields = (
        ("Control input", design.get("control")),
        ("Variant input", design.get("variant")),
        ("Executed command", execution.get("command")),
        ("Started at", execution.get("startedAt")),
        ("Finished at", execution.get("finishedAt")),
        ("Independent confirmation", execution.get("verifiedAt")),
        ("Primary execution SHA-256", execution.get("rawSha256")),
        ("Independent readback SHA-256", execution.get("readbackSha256")),
        ("Independent review", execution.get("review")),
        ("Evidence limits", execution.get("restrictions")),
    )
    values = [(label, text(value)) for label, value in fields if value]
    if type(execution.get("count")) is int:
        values.append(("Completed cases reported by the host runner", str(execution["count"])))
    return facts(*values) if values else ""


def render_current_quality(view):
    """Render the private current view. The caller owns evidence admission and verdicts."""
    candidate = view.get("candidate")
    candidate = candidate if isinstance(candidate, dict) else {}
    context = view.get("context")
    context = context if isinstance(context, dict) else {}
    projection = view.get("businessObligations") or {}
    scope = projection.get("scope") or {}
    links, legacy_link = view.get("links"), view.get("legacy")
    current_links, current_legacy = (None, None) if scope else (links, legacy_link)
    execution_status = view.get("executionStatus")
    if execution_status is None:
        execution_status = "COMPLETED" if view.get("execution") else "UNKNOWN"
    attempt = view.get("remoteAttempt")
    remote_details = ""
    if attempt:
        local = view.get("reviewMode") == "LOCAL_REVIEW"
        reason = {"REMOTE_IDENTITY_UNAVAILABLE": "Remote service identity unconfirmed",
                  "REMOTE_DESIGN_CAPABILITIES_UNVERIFIED": "Required design capabilities unconfirmed"}.get(attempt.get("reason"))
        outcome = {"NOT_STARTED": "The service confirmed no model call started", "FAILED": "The service recorded a remote design failure",
                   "UNKNOWN": "Remote design outcome unknown"}[attempt["outcome"]]
        cost = "No model charge (service receipt)" if attempt["cost"] == "NOT_INCURRED" else "Unknown"
        pre_dispatch = []
        if reason:
            outcome, cost = "The client did not submit a remote design request", "No model charge (request not submitted)"
            pre_dispatch.append(("Where it stopped", reason))
            if attempt["target"] != candidate:
                pre_dispatch.append(("Candidate for the original attempt", _current_text(attempt["target"]["commit"])))
        remote_details = '<section><h2>Original remote design attempt</h2>' + facts(
            ("Current review method", "Local independent review" if local else "Awaiting design or reviewer handoff"),
            ("Original attempt status", _current_state(attempt["status"], code=True)),
            ("Original remote outcome", outcome), ("Original model cost", cost), *pre_dispatch,
        ) + '</section>'
    request = view.get("request")
    topic = request.strip().splitlines()[0] if isinstance(request, str) and request.strip() else None
    if topic:
        topic = re.split(r"(?<=[.!?])\s+|(?<=[。！？])", topic, maxsplit=1)[0]
        topic = topic[:159].rstrip() + "…" if len(topic) > 160 else topic
    acceptance_scope = scope or projection.get("declaredRequired")
    summary = (
        '<section class="summary"><h2>Overall verdict</h2>'
        f'<p class="verdict">{_current_state(view.get("verdict"), code=True)}</p>'
        '<div class="summary-facts">'
        f'<p><strong>Execution</strong>{_current_state(execution_status, code=True)}</p>'
        f'<p><strong>Business acceptance</strong>{_current_state(view.get("acceptance"), code=True)}</p>'
        + _current_result_counts(view, projection) + '</div>'
        + (f'<article><h3>Business topic</h3><p>{_current_text(topic)}</p></article>' if topic else '')
        + '<div class="next"><h3>Release recommendation</h3>'
        f'<p>{_current_release_recommendation(view, acceptance_scope)}</p></div>'
        f'<article><h3>Next step</h3><p class="lines">{_current_text(_quality_next(view, context))}</p></article>'
        + "</section>"
    )
    attachment_gaps = view.get("attachmentGaps")
    attachment_items = [
        f"Original attachment {index + 1} is missing or changed." if type(index) is int and index >= 0 else index
        for index in attachment_gaps
    ] if isinstance(attachment_gaps, list) else attachment_gaps
    observations = _quality_details((
        ("Reported observations", context.get("observed")),
        ("Business blockers", context.get("businessBlockers")),
        ("Product blockers", context.get("productBlockers")),
        ("Unexecuted checks", context.get("notExecuted")),
        ("Risks", context.get("risks")),
    ))
    attached = _quality_list(attachment_items)
    legacy = view.get("legacyComparison") or {}
    legacy_checks = _quality_checks(view.get("checks"), english=True)
    comparison_provenance = _current_comparison_provenance(view)
    legacy_section = ""
    if legacy or legacy_checks or comparison_provenance or view.get("scopedVerdict"):
        comparison = facts(("Original comparison status", _current_state(legacy.get("status") or view.get("scopedVerdict"), code=True)))
        if legacy.get("reason"):
            comparison += f'<p class="lines">{_current_obligation_label(legacy["reason"])}</p>'
        legacy_section = ('<section><h2>Original independent comparison</h2>' + comparison + comparison_provenance
                          + legacy_checks + _quality_coverage(view.get("coverage")) + '</section>')
    results = (
        '<h2 class="print-heading">Test Results</h2>' + summary
        + remote_details
        + (f'<section><h2>Attachment gaps</h2>{attached}</section>' if attached else "")
        + _current_business_cases(projection)
        + _current_comparison(view)
        + _quality_result_links(view.get("artifactLinks"), current_links, current_legacy)
        + _quality_historical_failures(projection)
        + _current_retest(view)
        + _quality_defects_and_engineering(view, context, projection)
        + (f'<section><h2>Supplemental evidence and outstanding work</h2><p>These notes are outside the admitted evidence.</p>{observations}</section>' if observations else "")
    )

    identity = facts(
        ("Mission", _current_text(view.get("mission"))),
        ("Candidate commit", _current_text(candidate.get("commit"))),
        ("Git tree", _current_text(candidate.get("tree"))),
        ("Snapshot SHA-256", _current_text(view.get("assuranceSnapshot") or view.get("snapshot"))),
        ("Original comparison disposition", _quality_legacy_disposition(scope, english=True)),
        ("Records through", _current_text(view.get("cutoff"))),
        ("Progress", _current_state(view.get("status"), code=True)),
        ("Independent reviewer", _current_text(view.get("reviewer"))),
    )
    assignment = _quality_assignment(view.get("assignment"))
    supplemental = _quality_details((
        ("Execution environment (supplemental)", context.get("environment")),
        ("Original independent review (historical)", context.get("originalReview")),
        ("Independent readback", context.get("independentReadback")),
    ))
    if supplemental:
        supplemental = f'<section><h2>Supplemental records</h2><p>These notes are outside the official comparison.</p>{supplemental}</section>'
    obligations = []
    for historical, rows in ((False, projection.get("obligations", [])), (True, projection.get("history", []))):
        for row in rows:
            heading = escape(_current_case_title(row))
            case = _current_case_metadata(row)
            if historical and row.get("target"):
                case += _quality_target(row["target"], english=True)
            plan = _quality_obligation_plan(row, english=True)
            evidence = _quality_obligation_evidence(row, historical=historical, english=True)
            steps = _quality_list(row.get("steps"))
            phase = ' · Historical version' if historical else ''
            obligations.append(f'<details><summary>{heading}{phase}</summary>{case}<article><h3>Obligation and frozen plan</h3>'
                               f'{plan}{steps}</article><article><h3>Execution and review receipts</h3>{evidence}</article></details>')
    provenance = ('<section><h2>Business obligations and original evidence</h2>' + "".join(obligations) + '</section>') if obligations else ''
    work = (
        '<h2 class="print-heading">Quality Process</h2>'
        + f'<section><h2>Mission and provenance</h2>{identity}</section>'
        + _quality_original(view.get("request"), english=True)
        + _quality_handoff(view)
        + provenance
        + _quality_scope_history(projection.get("scopeHistory"), english=True)
        + _quality_reviewer_history(view.get("reviewerHistory"))
        + (f'<section><h2>Proposed test plan</h2>{assignment}</section>' if assignment else "")
        + _quality_contribution(view, context)
        + _quality_qi_capabilities(view, context)
        + supplemental
        + _quality_historical_context(view.get("historicalContext"), links if scope else None,
                                      legacy_link if scope else None)
        + legacy_section
        + _quality_history(view.get("previous"))
        + _quality_history(view.get("attempts"), attempts=True)
        + (f'<section><h2>Local evidence and historical reports</h2>{_quality_links(current_links, current_legacy, english=True)}</section>'
           if not scope else "")
    )
    head = _QUALITY_DOCUMENT.replace('<html lang="zh-CN">', '<html lang="en">').replace(
        'Poochon 当前质量报告', 'Poochon Quality Report')
    return head + _QUALITY_TABS + f'<div id="outcome">{results}</div><div id="work">{work}</div></main></body></html>'


_QUALITY_DOCUMENT = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>Poochon 当前质量报告</title>
<style>
:root{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:#f3f5f8;color:#182c40;font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
main{width:min(100%,54rem);margin:auto;padding:1.5rem 1.25rem 3rem}
h1,h2,h3{line-height:1.3;margin:0}
h1{font-size:1.65rem;margin-bottom:.75rem}
h2{font-size:1.18rem}
h3{font-size:1rem}
p{margin:.45rem 0}
section{padding:1.15rem;margin-top:.85rem;border:1px solid #d5dfe8;border-radius:.8rem;background:#fff}
article{margin:.85rem 0 0;padding-top:.75rem;border-top:1px solid #d5dfe8}
.summary{border-top:4px solid #225899}
.verdict{font-size:1.7rem;font-weight:740;margin:.38rem 0 .8rem}
.summary-facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.5rem 1rem}
.summary-facts p{margin:0}
.summary-facts strong{display:block;color:#46596a;font-size:.87rem}
.next{margin-top:.85rem;padding:.7rem .85rem;background:#edf4fc;border-radius:.45rem}
.next p{margin:.3rem 0 0}
.evidence-access,.coverage{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.65rem;margin-top:.75rem}
.coverage{grid-template-columns:repeat(3,minmax(0,1fr))}
.evidence-access article,.coverage article{margin:0;padding:.65rem .8rem;border:1px solid #d5dfe8;border-radius:.45rem}
.coverage dl{grid-template-columns:1fr;gap:.05rem}
.coverage dt:not(:first-child){margin-top:.3rem}
.case-meta{color:#46596a;font-size:.85rem}
.assertions{margin-top:.85rem;width:100%;border-collapse:collapse;table-layout:fixed;font-size:.92rem}
.assertions caption{font-weight:650;text-align:start;margin-bottom:.25rem}
.assertions th,.assertions td{border-top:1px solid #d5dfe8;padding:.42rem .4rem;text-align:start;vertical-align:top}
.assertions thead{background:#edf4fc}
.assertions th:first-child{width:36%}
.assertions th:last-child{width:21%}
.assertions th[scope=row]{font-weight:550}
details+details{border-top:1px solid #d5dfe8}
summary{cursor:pointer;font-weight:650;min-height:44px;padding:.6rem 0}
.pass{color:#086047}.fail{color:#9f2927}.pending{color:#794612}
.code,dt,small{color:#46596a}
.code{margin-left:.15rem;font:.73rem ui-monospace,monospace;vertical-align:middle}
.mono{font-family:ui-monospace,monospace}
dl{margin:.7rem 0 0;display:grid;grid-template-columns:minmax(7rem,10rem) minmax(0,1fr);gap:.35rem 1rem}
dd{margin:0;white-space:pre-wrap}
ul{margin:.4rem 0 0;padding-inline-start:1.25rem}
li+li{margin-top:.35rem}
.lines{white-space:pre-wrap}
.original{border-left:3px solid #afc2d5;padding-inline-start:.75rem}
.links small{display:block}
.links.compact{display:flex;flex-wrap:wrap;gap:.25rem 1.25rem}
.links.compact li{margin:0}
a{color:#1d5090;text-underline-offset:.18em}
a:focus-visible,input:focus-visible+label,summary:focus-visible{outline:2px solid #225899;outline-offset:3px}
input{position:absolute;width:1px;height:1px;clip-path:inset(100%)}
label{display:inline-flex;align-items:center;cursor:pointer;padding:.5rem .85rem;min-height:44px;
font-weight:630;border-bottom:3px solid transparent;color:#46596a}
input:checked+label{border-color:#225899;color:#194a86}
.print-heading{display:none}
@media screen{#results:checked~#work,#process:checked~#outcome{display:none}}
@media(max-width:32rem){main{padding:1rem .8rem 2rem}h1{font-size:1.4rem}section{padding:.85rem}
.evidence-access,.coverage{grid-template-columns:1fr}
.assertions{font-size:.79rem}.assertions th,.assertions td{padding:.38rem .2rem}
.summary-facts .code{display:block;margin:0}.verdict .code{display:inline-block}
dl{grid-template-columns:1fr;gap:.05rem}dt:not(:first-child){margin-top:.35rem}}
@media print{body{background:#fff}main{width:auto;padding:0}label{display:none}.print-heading{display:block;margin-top:1rem}
details::details-content{content-visibility:visible}thead{display:table-header-group}tr,h2,h3{break-inside:avoid}
h2,h3{break-after:avoid}}
</style></head><body><main>
"""

_QUALITY_TABS = """<h1>Poochon Quality Report</h1>
<input type="radio" name="view" id="results" checked><label for="results">Test Results</label>
<input type="radio" name="view" id="process"><label for="process">Quality Process</label>"""
