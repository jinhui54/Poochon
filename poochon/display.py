"""A local, static reading of a reviewed plan and its saved results. No execution."""
from datetime import datetime
from base64 import b64encode
from hashlib import sha256
import json
from html import escape
from math import isfinite
from pathlib import Path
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
    "REVIEWER_UNVERIFIED": ("评审身份尚未核实", "pending"),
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
    "CLOCK_SKEW": ("观察时间晚于当前设备时间，待核对时钟", "pending"),
    "INVALIDATED": ("证据已失效", "pending"),
    "HISTORICAL": ("历史证据", "pending"),
    "APPLICABLE": ("适用", "pass"),
    "NOT_APPLICABLE": ("不适用", "pending"),
    "UNKNOWN": ("未知", "pending"),
    "MET": ("已满足", "pass"),
    "BLOCKED": ("受阻", "pending"),
    "DEFERRED": ("已延后", "pending"),
    "NOT_STARTED": ("尚无已接纳的执行记录", "pending"),
    "NOT_RUN": ("暂无执行回执", "pending"),
    "PARTIALLY_EXECUTED": ("部分执行", "pending"),
    "COMPLETED": ("执行已结束", "pass"),
    "AWAITING_FREEZE": ("等待冻结计划", "pending"),
    "FAILURE_UNRESOLVED": ("原失败待核对", "pending"),
    "NONE": ("无原独立比对", "pending"),
}


def _quality_state(value, *, code=False):
    label, tone = _QUALITY_STATES.get(value, (value, "pending")) if isinstance(value, str) else (None, "pending")
    label = text(label)
    if code and isinstance(value, str) and value in _QUALITY_STATES and value not in ("NOT_STARTED", "NOT_RUN"):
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


def _quality_result_links(artifacts, material, legacy, zh=False):
    cards = []
    for kind, title in (("TEST_PLAN", "Test plan"), ("EXECUTION_EVIDENCE", "Execution evidence")):
        current = [row for row in artifacts or [] if row.get("kind") == kind]
        if zh:
            title, label = ("测试计划", "查看独立测试计划") if kind == "TEST_PLAN" else ("执行证据", "查看执行证据")
            current = [dict(row, label=label) for row in current]
        prior = [row for row in material or [] if row.get("kind") == kind]
        history = legacy if kind == "EXECUTION_EVIDENCE" else None
        cards.append(f'<article><h3>{title}</h3>'
                     + (_quality_links(current, None, compact=True, english=not zh) if current else
                        ("<p>本报告暂无正式索引。</p>" if zh else "<p>No official index for this report.</p>"))
                     + ((f'<p class="pending">{"补充材料及历史报告" if zh else "Supplemental material and historical reports"}</p>'
                         + _quality_links(prior, history, compact=True, english=not zh)) if prior or history else "")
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
        name = _check_name(row.get("name"), not english)
        cards.append(f'<article><h3>{text(name)} · {status}</h3>'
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
        "NOT_STARTED": "No execution receipt admitted", "NOT_RUN": "No execution receipt",
        "COMPLETED": "Execution complete", "INDEPENDENT_COMPARISON": "Independent comparison recorded",
        "REVIEWER_UNVERIFIED": "Reviewer identity not verified",
        "CLOCK_SKEW": "Observation later than this device's current time",
    }.get(value) or _current_label(value)
    if code and value in _QUALITY_STATES and value not in ("NOT_STARTED", "NOT_RUN"):
        label += f' <span class="code">{escape(value)}</span>'
    return f'<span class="{tone}">{label}</span>'


def _reader_state(value, zh=False, *, code=False):
    return _quality_state(value, code=code) if zh else _current_state(value, code=code)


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


def _check_name(name, zh):
    if not isinstance(name, str):
        return name
    branch, key = _observation_key(name)
    return f"{_COMPARISON_BRANCHES[branch][int(zh)]} · {key}" if branch else name


def _observation_label(name):
    branch, key = _observation_key(name)
    label = key.removesuffix("_expected").replace("_", " ").strip()
    label = label[:1].upper() + label[1:] if label else key
    return f"{_COMPARISON_BRANCHES[branch][0]} · {label}" if branch else label


def _current_comparison(view, zh=False):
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
            f'<tr><th scope="row">{escape(name if zh else _observation_label(name))}</th>'
            f'<td>{_current_value(check.get("expected"))}</td><td>{_current_value(check.get("actual"))}</td>'
            f'<td>{("一致" if check["status"] == "PASS" else "不一致") if zh else ("Matched" if check["status"] == "PASS" else "Differed")}</td></tr>'
            for name, check in checks
        )
        scenario = design.get(branch)
        cards.append(
            f'<article><h3>{aliases[1] if zh else aliases[0]}{"案例" if zh else " case"}</h3>'
            + (f'<p class="lines">{text(scenario)}</p>' if scenario else '')
            + (f'<p>{len(checks)} 项已记录观测中有 {count} 项符合独立预期。</p>' if zh else
               f'<p>{count} of {len(checks)} recorded observations matched the independent expectation.</p>')
            + _current_assertion_table(detail, "已记录观测" if zh else "Recorded observations", zh) + '</article>'
        )
    count = sum(len(rows) for rows in measured.values())
    case_word = "case" if len(measured) == 1 else "cases"
    observation_word = "observation" if count == 1 else "observations"
    restrictions = (view.get("execution") or {}).get("restrictions")
    limits = f'<h3>{"证据限制" if zh else "Evidence limits"}</h3><p class="lines">{text(restrictions)}</p>' if restrictions else ""
    if zh:
        return (f'<section><h2>独立对照</h2><p><strong>{len(measured)} 个已执行对照案例</strong>'
                f' · {count} 项已记录观测</p>{"".join(cards)}{limits}</section>')
    return (f'<section><h2>Independent comparison</h2><p><strong>{len(measured)} executed comparison '
            f'{case_word}</strong> · {count} recorded {observation_word}</p>{"".join(cards)}{limits}</section>')


def _verified_retest(view):
    return (view.get("status") == "INDEPENDENT_COMPARISON"
            and (view.get("comparisonIntegrity") or {}).get("status") == "VERIFIED")


def _current_result_counts(view, projection, zh=False):
    declared = projection.get("declaredRequired")
    cases = projection.get("obligations", [])
    required = set(declared or [])
    passed = sum(row.get("id") in required and row.get("status") == "PASS" for row in cases)
    blocked = sum(row.get("id") in required and row.get("status") == "BLOCKED" for row in cases)
    scope = ((f"{passed}/{len(required)} 通过" + (f" · {blocked} 阻塞" if blocked else "")) if zh else
             (f"{passed} of {len(required)} passed" + (f" · {blocked} blocked" if blocked else ""))) if declared is not None else ("完整范围待确认" if zh else "Full scope unconfirmed")
    if declared == []:
        scope = "未声明" if zh else "None declared"
    counts = [("必验案例" if zh else "Required cases", scope)]
    states = [state for row in cases for _, _, _, state in _quality_assertions(row)]
    if states:
        measured = sum(state != "NOT_VERIFIED" for state in states)
        counts.append((("义务断言" if zh else "Obligation assertions"),
                       (f'{states.count("PASS")}/{measured} 项实测通过' if zh else f'{states.count("PASS")} of {measured} measured passed')
                       if measured else ("尚无实测" if zh else "None measured yet")))
    comparison = [row["status"] for row in view.get("checks") or []
                  if _observation_key(row["name"])[0] and row.get("status") in ("PASS", "FAIL")]
    if comparison:
        counts.append((("对照观测" if zh else "Comparison observations"),
                       f'{comparison.count("PASS")}/{len(comparison)} 项一致' if zh else f'{comparison.count("PASS")} of {len(comparison)} matched'))
    findings = {row["id"]: row.get("state") for row in projection.get("findings", [])}
    confirmed = sum(state in ("OPEN", "RESOLVED") for state in findings.values())
    resolved = sum(state == "RESOLVED" for state in findings.values())
    counts.append((("独立缺陷发现" if zh else "Independent defect findings"),
                   (f"确认 {confirmed} · 已解决 {resolved}" if zh else f"{confirmed} confirmed · {resolved} resolved") if confirmed else
                   ("本记录尚无确认缺陷" if zh else "None confirmed in this record")))
    if any(item.get("decision") == "FAIL" for item in view.get("previous") or []):
        retest = {"PASS": "Current comparison passed", "FAIL": "Current comparison differs"}
        if zh:
            retest = {"PASS": "本次对照通过", "FAIL": "本次对照仍有差异"}
        counts.append((("独立复验" if zh else "Independent retest"),
                       retest.get(view.get("scopedVerdict"), "待核验" if zh else "Pending")
                       if _verified_retest(view) else ("未核验" if zh else "Not verified")))
    return "".join(f'<p><strong>{label}</strong>{value}</p>' for label, value in counts)


def _current_assertion_table(rows, title, zh=False):
    return (f'<table class="assertions"><caption>{title}</caption><thead><tr>'
            + ('<th scope="col">观测</th><th scope="col">预期</th><th scope="col">实际</th><th scope="col">结果</th>' if zh else
               '<th scope="col">Observation</th><th scope="col">Expected</th><th scope="col">Actual</th><th scope="col">Result</th>')
            + '</tr></thead><tbody>' + rows + '</tbody></table>') if rows else ""


def _quality_coverage(coverage, zh=False):
    if not isinstance(coverage, dict) or not coverage:
        return ""
    parts = []
    if "baseVerdict" in coverage:
        label = "Current" if coverage.get("baseFresh") is True else "Historical"
        if zh:
            label = "当前有效" if coverage.get("baseFresh") is True else "历史记录"
        parts.append(f'<p>{"原独立对照" if zh else "Original independent comparison"} · {_reader_state(coverage["baseVerdict"], zh)} · {label}</p>')
    if coverage.get("unresolved"):
        parts.append(f'<p class="lines"><strong>{"未覆盖范围" if zh else "Coverage gap"}</strong><br>{text(coverage["unresolved"])}</p>')
    obligations = coverage.get("obligations")
    if isinstance(obligations, list):
        for row in obligations:
            if not isinstance(row, dict):
                continue
            parts.append(f'<article><h3>{text(row.get("label"))} · {_reader_state(row.get("status"), zh)}</h3>'
                         + (f'<p class="lines">{text(row["gap"])}</p>' if row.get("gap") else "") + "</article>")
    return f'<section><h2>{"业务义务覆盖" if zh else "Business obligation coverage"}</h2>{"".join(parts)}</section>' if parts else ""


def _quality_history(rows, *, attempts=False, zh=False):
    if not isinstance(rows, list):
        return ""
    cards = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        state = _reader_state(row.get("state" if attempts else "decision"), zh, code=True)
        if row.get("reviewerIntegrity") == "UNVERIFIED":
            state += (" · 仅为历史观测，独立身份未核实。" if zh else " · Historical observation only. Reviewer identity not verified.")
        detail = []
        for key, title in (
            ("commit", ("候选提交" if zh else "Candidate commit")),
            ("challenge", ("执行挑战" if zh else "Challenge")),
            ("retryOf", ("重试的原挑战" if zh else "Challenge retried")),
            ("reviewerResumes", ("接续的原挑战" if zh else "Challenge continued")),
        ):
            if row.get(key):
                detail.append((title, _current_text(row[key])))
        for extra in row.get("additionalChecks", []):
            detail.append((("历史补充检查" if zh else "Historical additional check"), _current_text(extra["decision"] + " · " + extra["pin"])))
        failure = row.get("failure")
        if isinstance(failure, dict):
            for key, title in (
                ("kind", ("失败原因" if zh else "Failure reason")),
                ("startedAt", ("开始" if zh else "Started")),
                ("finishedAt", ("结束" if zh else "Finished")),
                ("review", ("保留的评审记录" if zh else "Retained review notes")),
            ):
                if failure.get(key):
                    detail.append((title, _current_text(failure[key])))
            if type(failure.get("exitCode")) is int:
                detail.append((("退出码" if zh else "Exit code"), str(failure["exitCode"])))
            for role, title in (("receipt", ("回执摘要" if zh else "Receipt digest")), ("stdout", ("标准输出摘要" if zh else "Stdout digest")), ("stderr", ("错误输出摘要" if zh else "Stderr digest"))):
                source = failure.get(role)
                if isinstance(source, dict) and source.get("sha256"):
                    detail.append((title, _current_text(source["sha256"])))
        cards.append(f'<article><h3>{state}</h3>{facts(*detail)}</article>')
    heading = ("执行尝试" if zh else "Execution attempts") if attempts else ("历史候选" if zh else "Previous candidates")
    return f'<section><h2>{heading}</h2>{"".join(cards)}</section>' if cards else ""


def _quality_assignment(value, zh=False):
    if isinstance(value, str):
        return _quality_list(value)
    if not isinstance(value, dict):
        return ""
    details = []
    for key, title in (
        ("risk", ("待独立复核的风险" if zh else "Risk selected for independent review")),
        ("investigation", ("核查范围" if zh else "Investigation")),
        ("control", ("对照" if zh else "Control")),
        ("variant", ("变体" if zh else "Variant")),
        ("observation", ("观测目标" if zh else "What to observe")),
        ("oracleDesign", ("建议判据" if zh else "Proposed criteria")),
        ("next", ("后续计划" if zh else "Plan follow-up")),
        ("reviewer", ("负责人" if zh else "Assigned to")),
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


def evidence_first(zh=False):
    """One recovery instruction for both comparison and scoped checks."""
    return ("先核对宿主进程和原始输出。正在运行时请等待，已有结果交独立评审。保留异常回执。只有确认尚未运行且已有授权时才执行。"
            if zh else
            "Check existing host runs and outputs first. Wait for active work. Give any results to the independent reviewer and retain failure receipts. Run only if confirmed unstarted and authorized.")


def pending_guidance(view, zh=False):
    count = len(view["pendingExtensions"])
    label = (f"{count} 项补测尚无正式回执。宿主执行状态未知。" if zh else
             f"Additional checks without receipts: {count}. Host execution is unknown. ")
    return label + evidence_first(zh)


def coverage_failure(coverage, zh=False):
    """Explain a failure from the accepted coverage groups, not the base verdict alone."""
    rows = (coverage or {}).get("obligations") or []
    conflicts = [row for row in rows if row.get("status") == "CONFLICT"]
    affected = conflicts or [row for row in rows if row.get("status") == "FAIL"]
    if not affected:
        return None
    title = affected[0].get("label") or affected[0]["id"]
    if conflicts:
        reason = (f"补测「{title}」的证据相互冲突。" if zh else
                  f"Conflicting results for the additional check: {title}.")
        action = ("先独立核对冲突证据，保留两次结果，核清前暂缓交付。" if zh else
                  "Resolve the conflicting evidence with the independent reviewer. Keep both results and hold release.")
    else:
        reason = f"补测「{title}」未通过。" if zh else f"Additional check failed: {title}."
        action = ("先核对补测失败原件。修复后按原判据独立复验。" if zh else
                  "Review the failed additional check. Independently retest the repair against the original expectations.")
    if coverage.get("baseVerdict") == "FAIL":
        reason += " 基础检查也未通过。" if zh else " The original check failed too."
    return reason, action


def historical_guidance(view, zh=False):
    problem = coverage_failure(view.get("coverage"), zh)
    if problem:
        action = problem[1]
    elif view.get("missionVerdict", view.get("verdict")) == "FAIL":
        action = ("保留原检查的失败。先核验失败证据，修复后按原预期独立复验。" if zh else
                  "Review the original failure. Independently retest any repair against the same expectations.")
    else:
        action = ("保留历史记录，先独立复核过期证据。" if zh else
                  "Keep the history. Have the independent reviewer check the expired evidence first.")
    if view.get("pendingExtensions"):
        action += " " + pending_guidance(view, zh)
    return action


def evidence_recovery(view):
    """Missing originals take priority over any conditional follow-up."""
    phase = view.get("status")
    if view.get("attachmentGaps") or phase == "INPUT_CHANGED":
        return "Check the missing or changed original inputs. Resume when inputs are restored or the reviewer confirms the scope."
    if phase == "EVIDENCE_UNAVAILABLE":
        return "Check the unavailable evidence originals and review the affected checks. Retain the existing history."
    if (view.get("reviewRecovery") or {}).get("problem") == "REVIEWER_THREAD_REQUIRED":
        return ("In the original Codex conversation, ask Poochon to arrange an independent replacement reviewer. "
                "Keep the existing records and do not repeat tests.")
    return None


def _host_name(view):
    return {"Codex":"Codex","Claude Code":"Claude Code","claude-code":"Claude Code"}.get(view.get("host", "Codex"), "Coding host")


def _quality_next(view, context):
    if view.get("status") == "REVIEWER_UNVERIFIED" and view.get("verdict") not in ("PASS","FAIL"):
        return "Preserve local evidence. Have a separate host reviewer check the original criteria and receipts. Do not repeat production actions."
    recovery = evidence_recovery(view)
    if recovery:
        return recovery
    phase = view.get("status")
    verdict = view.get("verdict")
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
    if phase == "REVIEW_OUTDATED":
        return historical_guidance(view, _reader_language(view))
    if view.get("pendingExtensions") and phase == "INDEPENDENT_COMPARISON" and verdict != "FAIL":
        return pending_guidance(view, _reader_language(view))
    problem = coverage_failure(view.get("coverage"), _reader_language(view))
    if verdict == "FAIL" and problem:
        return problem[1]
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
        "AWAITING_EVIDENCE": evidence_first(_reader_language(view)),
        "RETEST_REQUIRED": "Retest the current candidate against the original design.",
        "RESPONSE_UNKNOWN": "Use read-only recovery to find the original design receipt and retain the request.",
        "REMOTE_UNAVAILABLE": "Wait for the design service or have the independent reviewer confirm an authorized local route.",
        "REVIEWER_CONTINUATION_BLOCKED": "Have the original host confirm a reviewer who can continue, and retain the prior review record.",
        "REVIEWER_CONTINUED": "Continue this mission with the new independent reviewer and freeze the outstanding checks.",
    }
    return steps.get(phase, "Confirm the current stage and available evidence.")


def _quality_elapsed(start, finish, zh=False):
    if isinstance(start, str) and isinstance(finish, str):
        try:
            a, b = (datetime.fromisoformat(value.replace("Z", "+00:00")) for value in (start, finish))
            if a.tzinfo is not None and b.tzinfo is not None and b >= a:
                return f"{(b - a).total_seconds():.3f}" + (" 秒" if zh else " seconds")
        except ValueError:
            pass
    return "未知" if zh else "Unknown"


def _quality_contribution(view, context, zh=False):
    contributions, timings = [], []
    design = view.get("designReceipt") or {}
    if design:
        remote = design.get("source") == "REMOTE_QI"
        verified = (view.get("comparisonIntegrity") or {}).get("status")=="VERIFIED"
        origin = "Remote QI design advice" if remote else ("Local independent design" if verified else "Local comparison design")
        if zh:
            origin = "云端设计建议" if remote else ("本地独立设计" if verified else "本地对照设计")
        if remote:
            for item in view.get("processFacts") or []:
                if item.get("id") == "QI04" and item.get("role") == "PRIVATE_QI":
                    origin += {"HISTORY_REUSED": ("（复用本地原回执）" if zh else " (retained local receipt)"), "SERVICE_READBACK": ("（读回已保存的服务结果）" if zh else " (read back from the service)")}.get(
                        item.get("state"), "")
                    break
        detail = [(("风险" if zh else "Risk"), _current_text(design.get("risk"))), (("建议判据" if zh else "Suggested criteria") if remote else ("记录的判据" if zh else "Recorded criteria"), _current_text(design.get("oracle")))]
        if design.get("method"):
            detail.append((("建议测试方法" if zh else "Suggested test method"), (_quality_obligation_label if zh else _current_obligation_label)(design["method"])))
        if remote:
            methods = [f'{item["id"]} · {item["why"]}' for item in design.get("uses", [])]
            detail.append((("测试方法与目的" if zh else "Methods and purpose"), _quality_list(methods) or "Unknown"))
            if "processTiming" not in view:
                timings.append(("Remote design duration (service receipt)", metric(design.get("latencyMs"), " ms")))
        contributions.append(f'<article><h3>{origin}</h3>{facts(*detail)}</article>')
    execution = view.get("execution")
    if execution:
        if zh:
            contributions.append('<article><h3>原独立对照</h3><p>宿主完成项目检查，独立评审按原判据核对实际观测。</p></article>')
        else:
            contributions.append('<article><h3>Original independent comparison</h3><p>The project checks ran in the host. The independent reviewer compared their original observations with the criteria.</p></article>')
        timings.append(("Project execution duration", _quality_elapsed(execution.get("startedAt"), execution.get("finishedAt"), zh)))
    for row in (view.get("businessObligations") or {}).get("obligations", []):
        admitted = _quality_admitted(row)
        if not admitted:
            continue
        receipt = admitted[-1]
        contributions.append(f'<article><h3>{_current_text(row["objective"])}</h3>'
                             f'<p>{"独立评审" if zh else "Independent review"} · {_current_text(receipt.get("review"))}</p></article>')
        elapsed = _quality_elapsed(receipt.get("frozenAt"), receipt.get("checkedAt"), zh)
        timings.append(("Execution challenge to evidence admission", f'{_current_text(row["objective"])} · {elapsed}'))
    official_timings = []
    for item in view.get("processTiming") or []:
        label = item.get("label")
        if isinstance(label, str) and label.strip():
            unit = item.get("unit")
            if zh:
                unit = {"seconds": "秒", "calls": "次"}.get(unit, unit)
            value = metric(item.get("value"), f' {_current_text(unit)}' if unit else "")
            if value != "未记录":
                official_timings.append((_current_text(label), value))
    recorded_labels = {label for label, _ in official_timings}
    timings = official_timings + [(label, value) for label, value in timings if label not in recorded_labels]
    timings += [(label, "Unknown") for label in ("Total mission duration", "Actual cost") if label not in recorded_labels]
    if zh:
        time_labels = {
            "Recorded Private QI response time": "Private QI 响应时间",
            "Recorded Private QI rate estimate": "Private QI 按费率估算",
            "Total native host execution": "宿主执行合计",
            "Total independent rerun or readback": "独立复跑或读回合计",
            "Total elapsed time from independent observation to admission": "独立观测至接纳的累计间隔",
            "Remote QI requests for this report": "本次报告远程请求",
            "Total mission duration": "任务总时长", "Actual cost": "实际费用",
            "Execution challenge to evidence admission": "执行挑战签发至证据接纳",
            "Project execution duration": "项目执行时长",
            "Remote design duration (service receipt)": "远程设计耗时（服务回执）",
        }
        timings = [(time_labels.get(k, k), "未知" if v == "Unknown" else v) for k, v in timings]
    supplied = _quality_details(((("工作补充说明" if zh else "Supplemental contribution notes"), context.get("contributions")),
                                 (("补充计时" if zh else "Supplemental timing"), context.get("timing"))))
    return (
        ('<section><h2>质量工作与用时</h2>' if zh else '<section><h2>Quality work and timing</h2>')
        + ("".join(contributions) if contributions else ("<p>暂无正式质量工作回执。</p>" if zh else "<p>No official quality work receipt recorded.</p>"))
        + facts(*timings)
        + (f'<p>{"补充说明未计入正式证据。" if zh else "Supplemental notes are outside the admitted evidence."}</p>{supplied}'
           + ('<details><summary>补充说明来源</summary>' if zh else '<details><summary>Sources for supplemental notes</summary>')
           + _quality_links(view.get("links"), None, english=not zh) + '</details>' if supplied else "")
        + "</section>"
    )


def _quality_original(value, *, english=False):
    label, render_text = ("Original acceptance request", _current_text) if english else ("原始验收请求", text)
    return (f'<section><details><summary>{label}</summary>'
            f'<p class="lines original">{render_text(value)}</p></details></section>')


def _quality_material_originals(view, zh=False):
    rows = [row for row in view.get("links") or [] if row.get("available") is True and _quality_href(row.get("href"))]
    return (f'<details><summary>{"打开补充材料原件" if zh else "Open original supplemental material"}</summary>'
            + _quality_links(rows, None, english=not zh) + '</details>') if rows else ""


def _quality_historical_context(context, links, legacy, zh=False):
    context = context or {}
    detail = _quality_details((
        (("当时的观测" if zh else "Observations at the time"), context.get("observed")),
        (("当时的业务阻塞" if zh else "Business blockers at the time"), context.get("businessBlockers")),
        (("当时的产品阻塞" if zh else "Product blockers at the time"), context.get("productBlockers")),
        (("当时未执行" if zh else "Unexecuted at the time"), context.get("notExecuted")),
        (("当时的风险" if zh else "Risks recorded at the time"), context.get("risks")),
        (("缺陷备注" if zh else "Defect notes"), context.get("defects")),
        (("工程备注" if zh else "Engineering notes"), context.get("engineering")),
        (("覆盖备注" if zh else "Coverage notes"), context.get("coverageMetrics")),
        (("当时的执行环境" if zh else "Execution environment at the time"), context.get("environment")),
        (("原始独立评审备注" if zh else "Original independent review notes"), context.get("originalReview")),
        (("独立读回备注" if zh else "Independent readback notes"), context.get("independentReadback")),
        (("质量工作备注" if zh else "Quality work notes"), context.get("contributions")),
        (("用时备注" if zh else "Timing notes"), context.get("timing")),
        (("能力备注" if zh else "Capability notes"), context.get("qiCapabilities")),
    ))
    if not detail and not links and not legacy:
        return ""
    candidate = (context.get("candidate") or {}).get("commit")
    provenance = [(label, text(value)) for label, value in
                  ((("材料对应候选" if zh else "Candidate for these materials"), candidate), (("记录时间" if zh else "Recorded at"), context.get("asOf"))) if value]
    heading = ('<section><details><summary>历史补充记录</summary>'
               '<p>这些记录仅反映当时情况。当前范围与下一步见测试结果。</p>' if zh else
               '<section><details><summary>Historical supplemental records</summary>'
               '<p>These records reflect their original context. See Test Results for the current scope and next step.</p>')
    return (heading
            + (facts(*provenance) if provenance else "") + detail
            + (_quality_links(links, legacy, english=not zh) if links or legacy else "") + '</details></section>')


def _quality_findings(projection, zh=False):
    findings = {row["id"]: row for row in projection.get("findings", [])}
    states = ({"RESOLVED": "复验已解决", "OPEN": "未解决", "REVIEW_REQUIRED": "等待独立评审"} if zh else
              {"RESOLVED": "Resolved on retest", "OPEN": "Open", "REVIEW_REQUIRED": "Awaiting independent review"})
    summary = ('<p>缺陷总数未知；以下仅统计已记录的独立发现。</p>' if zh else
               '<p>The total number of defects is unknown. These counts cover recorded independent findings.</p>')
    labels = (("确认缺陷", "已解决", "未解决", "待评审的历史发现") if zh else
              ("Confirmed defects", "Resolved", "Open", "Historical findings awaiting review"))
    summary += facts((labels[0], str(sum(row.get("state") in ("OPEN", "RESOLVED") for row in findings.values()))),
                     (labels[1], str(sum(row.get("state") == "RESOLVED" for row in findings.values()))),
                     (labels[2], str(sum(row.get("state") == "OPEN" for row in findings.values()))),
                     (labels[3], str(sum(row.get("state") == "REVIEW_REQUIRED" for row in findings.values()))))
    entries = []
    for row in findings.values():
        candidate = row.get("candidate") or {}
        entries.append(
            f'<article><h3>{_current_text(row.get("id"))} · {_current_text(row.get("title"))}</h3>'
            + facts((("关联案例" if zh else "Related case"), _current_text(row.get("caseId"))),
                    (("状态" if zh else "Status"), _current_text(states.get(row.get("state")))),
                    (("原因" if zh else "Cause"), _current_text(row.get("cause"))),
                    (("修复验证" if zh else "Repair verification"), _current_value(row.get("repairObservedAt"))),
                    (("复发状态" if zh else "Recurrence"), _quality_obligation_label(row.get("recurrenceStatus")) if zh else _current_label(row.get("recurrenceStatus"))),
                    (("旧修复待核原件" if zh else "Prior repair awaiting original evidence"), _current_value(row.get("unverifiedRepairReceipt"))),
                    (("当前证据有效性" if zh else "Current evidence validity"), ("观察时间晚于当前设备时间，请核对时钟" if zh else "Observation later than this device's current time. Check clocks")
                     if row.get("repairEvidenceValidity") == "CLOCK_SKEW" else _current_value(row.get("repairEvidenceValidity"))),
                    (("适用于本版本" if zh else "Applies to this version"), _current_value(row.get("currentApplicability"))),
                    (("当前证据评估" if zh else "Current evidence assessment"), ("核对时钟后重读原修复回执" if zh else "Check clocks, then reread the original repair receipt")
                     if row.get("currentApplicabilityReason") == "REPAIR_EVIDENCE_CLOCK_SKEW"
                     else _current_value(row.get("currentApplicabilityReason"))),
                    (("修复回执" if zh else "Repair receipt"), _current_value(row.get("repairReceipt"))),
                    (("原失败候选" if zh else "Candidate with the original failure"), _current_text(candidate.get("commit"))),
                    (("独立回执摘要" if zh else "Independent receipt digest"), _current_text(row.get("receipt"))))
            + "".join(facts((("早期修复" if zh else "Earlier repair"), _current_text(r["repair"])),
                            (("新失败" if zh else "New failure"), _current_text(r["failure"])),
                            (("同根因依据" if zh else "Why the same root cause"), _current_text(r["basis"]))) for r in row.get("recurrences", []))
            + "</article>"
        )
    return summary + "".join(entries)


def _quality_defects_and_engineering(view, context, projection, zh=False):
    originals = _quality_material_originals(view, zh)
    defects = _quality_list(context.get("defects")) if originals else ""
    engineering = _quality_list(context.get("engineering")) if originals else ""
    metrics = _quality_list(context.get("coverageMetrics")) if originals else ""
    defects = _quality_findings(projection, zh) + (
        f'<details><summary>{"补充缺陷备注" if zh else "Supplemental defect notes"}</summary>' + defects + originals + '</details>' if defects else "")
    engineering = (f'<article><h3>{"工程验证" if zh else "Engineering verification"}</h3>' + engineering + '</article>') if engineering else ''
    coverage = (f'<article><h3>{"覆盖率测量" if zh else "Coverage measurements"}</h3>' + metrics + '</article>' if metrics
                else ('<p>代码覆盖率未知。</p>' if zh else '<p>Code coverage is unknown.</p>'))
    return (f'<section><h2>{"缺陷与复验" if zh else "Defects and retest"}</h2>{defects}</section>'
            f'<section><h2>{"工程验证与覆盖率" if zh else "Engineering verification and coverage"}</h2>{engineering}{coverage}{originals if engineering or metrics else ""}</section>')


def _quality_qi_capabilities(view, context, zh=False):
    labels = ("Requirement interpretation", "Source investigation", "Risk selection", "Test strategy", "Test design and criteria", "Execution and evidence", "Quality decision", "Follow-up decision")
    roles = {"PRIVATE_QI": "Private QI", "REVIEWER": "Independent reviewer", "HOST": "Execution host",
             "PUBLIC_CLIENT": "Poochon client", "FOUNDER": "Founder"}
    states = {"HISTORY_REUSED": "Reused historical record", "SERVICE_READBACK": "Read back the stored service result",
              "RECORDED": "Recorded", "CURRENT": "Current",
              "NOT_RUN": "Not executed", "UNKNOWN": "Unknown"}
    if zh:
        labels = ("需求理解", "来源核查", "风险选择", "测试策略", "测试设计与判据", "执行与证据", "质量裁决", "后续决策")
        roles = {"PRIVATE_QI": "Private QI", "REVIEWER": "独立评审", "HOST": "执行宿主",
                 "PUBLIC_CLIENT": "Poochon 客户端", "FOUNDER": "Founder"}
        states = {"HISTORY_REUSED": "复用历史记录", "SERVICE_READBACK": "已读回服务端原结果",
                  "RECORDED": "已记录", "CURRENT": "当前记录", "NOT_RUN": "未执行", "UNKNOWN": "未知"}
    by_id = {}
    for item in view.get("processFacts") or []:
        identifier, role, state, detail = (item.get(key) for key in ("id", "role", "state", "detail"))
        summary = (roles.get(role, role), states.get(state, state))
        labels_and_detail = " · ".join(text(value) for value in (*summary, None if zh else detail) if value)
        if zh and detail:
            labels_and_detail += f'<details><summary>原始工作记录</summary>{text(detail)}</details>'
        if labels_and_detail:
            by_id.setdefault(identifier, []).append(f'<li>{labels_and_detail}</li>')
    details = []
    for index, label in enumerate(labels, 1):
        identifier = f'QI{index:02}'
        entries = by_id.get(identifier)
        value = f'<ul class="lines">{"".join(entries)}</ul>' if entries else ("未记录" if zh else "Unrecorded")
        details.append((f'{identifier} · {label}', value))
    originals = _quality_material_originals(view, zh)
    supplementary = _quality_list([
        entry for entry in context.get("qiCapabilities") or []
        if isinstance(entry, str) and re.fullmatch(r"QI0[1-8][\s:：–·-]+.+", entry.strip())
    ]) if originals else ""
    return (f'<section><h2>{"质量贡献" if zh else "Quality contributions"}</h2>{facts(*details)}'
            + (f'<details><summary>{"补充说明" if zh else "Supplemental notes"}</summary>{supplementary}{originals}</details>' if supplementary else '')
            + '</section>')


_QUALITY_OBLIGATION_LABELS = {
    "READY_NOT_ATTEMPTED": "已冻结，尚无正式执行回执",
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
    "EVIDENCE_CLOCK_SKEW": "观察时间晚于当前设备时间，待核对时钟",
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
    "QUALIFY_FAILURE": "由独立评审核实失败原因",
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
        "READY_NOT_ATTEMPTED": "Frozen check. Host execution is unconfirmed",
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
        "EVIDENCE_CLOCK_SKEW": "Observation is later than this device's current time. Check the clocks",
        "INDEPENDENT_READBACK": "Independent readback",
        "QUALIFY_FAILURE": "Have the independent reviewer establish the cause",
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
            and receipt.get("disposition") != "MEASUREMENT_ERROR"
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


def _quality_scope(projection, *, plan=False, english=False):
    phrase = _current_phrase if english else _original_phrase
    show_text = _current_text if english else text
    show_value = _current_value if english else _quality_value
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
    show_names = _current_names if english else names
    details = [(phrase("完整性"), phrase(extent)),
               (phrase("必验规模"), str(len(declared)) if declared is not None else phrase("待确认")),
               (phrase("明确延后"), show_names(deferred))]
    if scope:
        bound = ("本候选" if scope.get("candidateBound") is True else "早期候选"
                 if scope.get("candidateBound") is False else "见范围原件")
        details.extend(((phrase("范围版本"), show_value(scope.get("revision"))),
                        (phrase("候选绑定"), phrase(bound)),
                        (phrase("范围摘要"), show_text(scope.get("pin"))),
                        (phrase("范围依据"), show_text(scope.get("reason")))))
        if scope.get("legacyDisposition"):
            details.append((phrase("原比对处置"), _quality_legacy_disposition(scope, english=english)))
    if not plan:
        details.insert(0, (phrase("业务义务裁决"), _reader_state(projection.get("verdict"), not english, code=True)))
    return facts(*details) + (
        f'<p>{phrase("必验清单已列名、尚未登记计划")}</p>{_quality_list(missing)}' if missing else ""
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


# A report reads the admitted projection. It cannot change a verdict or admit evidence.
def _request_text(request):
    return re.sub(r"/poochon:poochon\b|\[\$poochon\]\([^\n]*?\)|\$poochon\b|&#(?:x20|32);", " ", request, flags=re.I)


def _reader_language(view):
    # The user's question takes precedence over the language of a test author or case ID.
    sample = _request_text(str(view.get("request") or ""))
    # Ignore references when weighting the language, but keep them in the original request.
    sample = re.sub(r"https?://[^\s\u3400-\u9fff]+|\b(?:mission-)?[0-9a-f]{12,}\b", " ", sample, flags=re.I)[:320].strip()
    if not re.search(r"[a-zA-Z]{2,}|[\u3400-\u9fff]{2}", sample):
        rows = (view.get("businessObligations") or {}).get("obligations", [])
        sample = " ".join(_case_name(r) for r in rows)
    return len(re.findall(r"[\u3400-\u9fff]", sample)) >= min(8, max(2, len(sample) // 6))


def _case_name(row):
    return ((row.get("definition") or {}).get("businessTitle") or (row.get("case") or {}).get("title")
            or row.get("objective") or (row.get("case") or {}).get("id") or row["id"])


def _case_result_label(code, zh=False):
    if code == "NOT_RUN":
        return "暂无执行回执" if zh else "No execution receipt"
    if zh:
        return {"PASS": "通过", "FAIL": "失败", "BLOCKED": "受阻", "NOT_VERIFIED": "尚未验证",
                "DEFERRED": "延后", "NOT_APPLICABLE": "不适用"}.get(code, code)
    return code.replace("_", " ")


def _case_dimensions(row):
    definition = row.get("definition") or {}
    return (definition.get("priority", "Unknown"), row["status"],
            definition.get("primaryTestType") or (row.get("case") or {}).get("type") or "Unknown")


def _attention(row):
    priority, status, _ = _case_dimensions(row)
    risk = {"P00": 0, "P0": 1, "P1": 2, "P2": 3}.get(priority, 2)
    if status in ("DEFERRED", "NOT_APPLICABLE"):
        return 9, 0
    if status == "PASS":
        return 8, risk
    return (risk if risk < 2 else 2, {"FAIL": 0, "BLOCKED": 1}.get(status, 2))


def _rate(numerator, denominator):
    return f"{numerator}/{denominator} ({numerator / denominator:.1%})" if denominator else "Unknown"


def _metric(container, key):
    value = container.get(key) or {}
    if value.get("status") == "NOT_APPLICABLE":
        return "N/A"
    if value.get("status") != "KNOWN":
        return "Unknown"
    return _rate(value.get("numerator"), value.get("denominator"))


def _short(value, limit=115):
    words = " ".join((value or "").split())
    return escape(words[:limit].rstrip() + ("…" if len(words) > limit else ""))


def _case_summary(projection, zh):
    rows = projection.get("obligations", [])
    if not projection.get("scope"):
        return ""
    declared = set(projection.get("declaredRequired") or [])
    passed = sum(r["id"] in declared and r["status"] == "PASS" for r in rows)
    failed = sum(r["id"] in declared and r["status"] == "FAIL" for r in rows)
    current = projection["scope"].get("candidateBound") is True
    done = passed + failed
    professional = projection.get("professional", {})
    requirements = professional.get("requirements", {})
    risks = professional.get("coreRisks", {})
    def item(label, value):
        if zh and value == "Unknown":
            value = "未知"
        return f'<div><span>{label}</span><b>{value}</b></div>'
    total = item("必验完成" if zh else "Required cases decided",
                 _rate(done, len(declared)) if current else "Unknown")
    if professional:
        total = item("必验完成" if zh else "Required cases decided", _metric(professional["cases"], "requiredCompletion"))
    registered = f"{len(rows)} 条登记" if zh else f"{len(rows)} registered"
    metrics = [
        ("已裁决必验通过率" if zh else "Pass rate of decided cases", _metric(professional["cases"], "adjudicatedPass") if professional else (_rate(passed, done) if current else "Unknown")),
        ("需求验证覆盖率" if zh else "Requirements verified", _metric(requirements, "verificationCoverage")),
        ("需求满足率" if zh else "Requirements met", _metric(requirements, "satisfaction")),
        ("核心风险验证覆盖率" if zh else "Critical risks checked", _metric(risks, "verificationCoverage"))]
    states = [("PASS","通过"), ("FAIL","失败"), ("BLOCKED","阻塞"), ("NOT_RUN",_case_result_label("NOT_RUN", zh)),
              ("NOT_VERIFIED","未验证"), ("DEFERRED","延后"), ("NOT_APPLICABLE","不适用")]
    counts = []
    for code, name in states:
        size = sum(r["status"] == code for r in rows)
        if size or code != "NOT_APPLICABLE":
            counts.append(f'<span>{name if zh else _case_result_label(code).title()} <b>{size}</b></span>')
    note = ""
    if not current:
        note = "当前版本尚未重新绑定原范围。" if zh else "This scope is not bound to the current revision."
    elif not done:
        note = "尚无有效的必验结论。" if zh else "No required case has a current decision."
    if current and professional:
        unresolved = sum(r.get("status") == "NOT_VERIFIED" for r in requirements.get("items", []))
        if unresolved:
            note += (f" {unresolved} 项需求尚未核实。满足率只计已证实通过的需求，未核实不计为失败。" if zh else
                     f" Requirements still unverified: {unresolved}. Only confirmed passes count toward requirements met. Unverified requirements are not failures.")
    if not professional:
        note += (" 原登记缺少完整需求和核心风险清单。" if zh else
                 " The original record has no confirmed requirements or risk inventory.")
    return ('<div class="completion">' + total + '<div class="distribution"><b>' + registered + '</b>'
            + "".join(counts) + '</div></div><div class="rates">'
            + "".join(item(*pair) for pair in metrics) + '</div>'
            + (f'<p class="case-meta">{note}</p>' if note else ''))


def _case_links(entry):
    refs = entry.get("checkRefs", {})
    return ", ".join(key + (" (" + ", ".join(refs[key]) + ")" if key in refs else "")
                     for key in entry["caseIds"])


def _verified_outcomes(profile, verified, zh):
    """Surface only complete labels with a current admitted case behind them."""
    keys = {_case_key(row) for row in verified}
    titles = []
    for item in (profile.get("requirements") or {}).get("items", []):
        if item.get("status") != "PASS" or not item.get("caseIds") or not keys.issuperset(item["caseIds"]):
            continue
        title = _handoff_safe(item.get("title")).rstrip("。.")
        if title and len(title) <= (42 if zh else 95) and title not in titles:
            titles.append(title)
    return ("」和「" if zh else "” and “").join(escape(t) for t in titles[:2])


def _reason_and_next(view, projection, context, zh):
    host = _host_name(view)
    if view.get("status") == "REVIEWER_UNVERIFIED" and view.get("verdict") not in ("PASS","FAIL"):
        return (("原对照缺少可核实的评审身份。记录仍在，不能据此确认通过。" if zh else
                 "Reviewer identity was not verified for the original comparison. Its recorded outcome cannot establish a pass."),
                ("Poochon · 请不同于开发者的宿主评审先核对原始记录，不重复生产操作。" if zh else
                 _quality_next(view, context)))
    verdict = view.get("verdict")
    rows = sorted(projection.get("obligations", []), key=_attention)
    required = [r for r in rows if r.get("required")]
    pending = [r for r in required if r["status"] not in ("PASS", "FAIL")]
    failed = next((r for r in required if r["status"] == "FAIL"), None)
    standard = _current_text(_quality_next(view, context))
    if view.get("attachmentGaps") or view.get("status") in ("INPUT_CHANGED","EVIDENCE_UNAVAILABLE"):
        return (("原始材料缺失或已变化。需要先核对来源，保留此前结论。" if zh else
                 "Some original material is missing or changed. Check its source before relying on the result."),
                "Poochon · 找回并核验原记录，无法核验的范围继续保留限制。" if zh else standard)
    if (view.get("reviewRecovery") or {}).get("problem") == "REVIEWER_THREAD_REQUIRED":
        return (("旧记录中的评审标识无法对应到 Codex 线程，当前验收尚未核实。" if zh else
                 "The saved reviewer name does not identify a Codex conversation. Independent review is still pending."),
                ("回到原 Codex 会话，请 Poochon 安排新的独立评审。保留原记录，无需重跑测试。" if zh else standard))
    if failed:
        subject = _short(_case_name(failed)).rstrip("。.")
        if failed.get("reason") == "CONFLICT":
            return ((f"「{subject}」在同一版本的独立证据有冲突，需要先确认失败原因。" if zh else
                     f"Independent evidence conflicts for {subject} on the same version."),
                    ("Poochon · 由独立评审核对原始证据和量测，再决定是否需要修复或复验。" if zh else
                     "Poochon · Have the independent reviewer reconcile the original evidence and measurement "
                     "before assigning a repair or retest."))
        risk = _short(failed.get("risk") or failed.get("objective"))
        issue = (f"未通过的检查是「{subject}」。影响范围见下方失败记录。" if zh else
                 f"Failed check: {subject}. See the difference between the expected and observed results below.")
        if risk:
            issue = (f"「{subject}」未满足预期。需要防止的后果是{risk.rstrip('。')}。" if zh else
                     f"Failed check: {subject}. Risk: {risk.rstrip('.')}.")
        if not _quality_admitted(failed):
            return issue, ("Poochon · 先核验保留的失败和同版本证据，不能用较新的通过记录抵消失败。" if zh else
                           "Poochon · Resolve the retained failure against the original evidence before assigning a fix.")
        finding = _open_finding(failed, projection.get("findings", []))
        ref = escape(_case_key(failed))
        if finding and finding.get("title"):
            title = _short(finding["title"]).rstrip("。.")
            issue = f"{ref} · {title}。" if zh else f"{ref} · {title}."
            if risk:
                issue += f" 影响 · {risk.rstrip('。')}。" if zh else f" Risk · {risk.rstrip('.')}."
        if not finding:
            return issue, (f"Poochon · 独立评审先核对 {ref} 的预期与实测，区分产品、测试、环境和证据问题。确认产品根因后再登记并交接修复。" if zh else
                           f"Poochon · Trace the first expected vs. actual difference for {ref}. Have the reviewer separate product, test, environment and evidence issues before assigning a fix.")
        if failed.get("environment") != "ISOLATED" or failed.get("reason") != "ADMITTED_FAILURE":
            return issue, ("Poochon · 先查验失败原件和操作授权。" if zh else
                           "Poochon · Check the source evidence and authority before assigning a fix.")
        return issue, (f"{host} · 先修复 {ref} 的实际偏差。Poochon 按原预期独立复验。" if zh else
                       f"{host} · Trace the first expected vs. actual difference for {ref}. Have Poochon independently retest the fix.")
    if verdict == "FAIL":
        problem = coverage_failure(view.get("coverage"), zh)
        if problem:
            return _current_text(problem[0]), _current_text(problem[1])
        return (("原有独立检查仍有失败。其他通过项不能消除这一差异。" if zh else
                 "The original independent check failed. Other passing checks do not resolve it."),
                f"{host} · 先查原始失败，改动后由独立评审按原预期复验。" if zh else standard)
    if projection.get("openScope") and projection.get("scope"):
        return (("这份计划对应此前版本。原有结论不能直接用于当前版本。" if zh else
                 "The plan belongs to a different revision. Its results cannot establish readiness here."),
                "Poochon · 核对当前改动与影响，重新绑定适用案例。" if zh else
                "Poochon · Review the changes and bind the relevant cases to this revision.")
    if pending:
        clock = sum(r.get("reason") == "EVIDENCE_CLOCK_SKEW" for r in pending)
        stale = sum(r.get("reason") in ("EVIDENCE_EXPIRED", "EVIDENCE_INVALIDATED") for r in pending)
        production = [r for r in pending if r.get("reason") == "PRODUCTION_AUTHORITY_UNVERIFIED"]
        subject = _short(_case_name(pending[0])).rstrip("。.")
        if clock:
            other = len(pending) - clock - stale
            note = ((f"另有 {stale} 项旧证据需复核。" if stale else "")
                    + (f"另有 {other} 项待处理。" if other else "")) if zh else (
                (f" {stale} other checks need evidence review." if stale else "")
                + (f" {other} other checks remain open." if other else ""))
            return ((f"{clock} 项观察时间晚于当前设备时间，暂不能认定过期或通过。原回执保留。{note}" if zh else
                     f"{clock} {'observation is' if clock == 1 else 'observations are'} later than this device's current time. This does not establish expiry or a current pass. Original receipts remain.{note}"),
                    "Poochon · 核对设备与证据来源的 UTC 时钟和原始时间戳。校正时钟后重新读取原回执。仍在原有效期内则无需重跑，超时才补独立验证。" if zh else
                    "Poochon · Check the device and source UTC clocks and original timestamps. Reread the receipt after correcting the clock. If it is within the original age limit, no rerun is needed. Otherwise renew independent verification.")
        if stale and production:
            blocked = sum(r["status"] == "BLOCKED" for r in pending)
            return ((f"{blocked} 项必验受阻，其中 {len(production)} 项缺少生产执行授权或独立读回依据。另有 {stale} 项证据需要复核，尚无依据认定缺陷复发。" if zh else
                     f"{blocked} required checks are blocked, including {len(production)} awaiting production authority or independent readback. {stale} need evidence revalidation. Expiry alone does not establish recurrence."),
                    "项目负责人先核对已有操作和授权。Poochon 复核过期证据，不重复提交生产操作。" if zh else
                    "Owner · Confirm prior operations and authority. Poochon should recheck stale evidence without repeating any production write.")
        if stale:
            reasons = (f"{stale} 项证据已到期或无法核实。历史复验仍保留，没有新的失败就不能认定缺陷复发。" if zh else
                       f"{stale} required checks need fresh or restored evidence. That does not show a defect returned.")
            return reasons, ("Poochon · 先核对原件、适用版本和有效期，仅补必要的独立验证。" if zh else
                             "Poochon · Check the original evidence, version and validity window before repeating any check.")
        if production:
            return ((f"{len(pending)} 项必验尚缺结论，其中 {len(production)} 项缺少可信的生产执行或独立读回依据。已有结果不能证明实际交付。" if zh else
                     f"{len(pending)} required checks remain undecided. {len(production)} need authorized production evidence and independent readback."),
                    "项目负责人核对现有授权，独立评审先确认原操作状态。不要重复提交。" if zh else
                    "Owner and reviewer · Check existing authority and read back any prior operation before acting.")
        unconfirmed = sum(r["status"] == "NOT_RUN" for r in pending)
        if unconfirmed:
            return ((f"{len(pending)} 项必验待判定，其中 {unconfirmed} 项尚无执行回执。无法据此判断是否已运行。" if zh else
                     f"{len(pending)} required checks await a decision. Missing receipts ({unconfirmed}) do not establish whether a check ran."),
                    "Poochon · " + evidence_first(zh))
        return ((f"仍有 {len(pending)} 项必验缺少结论。优先核实「{subject}」。" if zh else
                 f"{len(pending)} required checks still need a decision. Start with {subject}."),
                "Poochon · 按下方前置条件和原判据补验，先解除阻塞。" if zh else standard)
    profile = projection.get("professional") or {}
    for kind in ("requirements", "coreRisks"):
        inventory = profile.get(kind)
        if not inventory:
            continue
        unresolved = [item for item in inventory["items"] if item["status"] == "NOT_VERIFIED"]
        if not inventory["confirmedComplete"] or unresolved:
            issue = _short(unresolved[0]["title"]) if unresolved else ("本轮范围" if zh else "the scope of this change")
            return ((f"已完成的检查不足以确认全部要求。仍需核实「{issue}」。" if zh else
                     f"The existing checks leave a gap. Confirm {issue}."),
                    "Poochon · 请独立评审核对本轮清单，补齐缺失的必验案例并按原预期取证。" if zh else
                    "Poochon · Confirm the inventory with the reviewer. Add missing required checks before testing against the original criteria.")
    if verdict == "PASS":
        verified = [r for r in required if r.get("status")=="PASS" and _quality_admitted(r)]
        if verified and len(verified)==len(required):
            names = " · ".join(_short(_case_name(r), 60).rstrip("。.") for r in verified[:2])
            held = [r for r in rows if r["status"] not in ("PASS","FAIL","NOT_APPLICABLE")]
            limit = _short(_case_name(held[0]), 60) if held else ""
            detail = (f"本轮 {len(verified)} 项必验均通过，已核实「{names}」。" if zh else
                      (f"The required check passed for {names}." if len(verified)==1 else f"All {len(verified)} required checks passed, including {names}."))
            outcomes = _verified_outcomes(profile, verified, zh)
            local = all(r.get("environment") == "ISOLATED" for r in verified)
            if outcomes:
                readback = all(r.get("method") in {"SINGLE_EXECUTION", "INDEPENDENT_READBACK"} for r in verified)
                if zh:
                    how = "独立读回" if readback else "独立核验"
                    where = "在隔离环境中" if local else ""
                    detail = f"{len(verified)} 项必验{where}通过。{how}的样本符合「{outcomes}」的要求。"
                else:
                    how = "Independent readback" if readback else "Independent verification"
                    where = " in an isolated environment" if local else ""
                    detail = f"Required checks passed{where}. {how} checked the selected examples against “{outcomes}”."
            if limit:
                detail += (f"「{limit}」不在已通过范围内。" if zh else f" This does not establish {limit}.")
            elif not outcomes or not local:
                detail += ("结论仅适用于所列版本与环境，未验证其他部署。" if zh else
                           " The evidence applies only to the listed revision and environment.")
            return detail, (("你 · 若交付依赖「" + limit + "」，先确认其条件并补验。" if zh else
                             f"You · Hold delivery if it depends on {limit}. Confirm prerequisites before further checks.") if limit else
                            ("你 · 核对交付版本和环境。若与报告不同，先由 Poochon 复验受影响行为。" if zh else
                             "You · Match the delivery revision and environment to this report. Have Poochon retest affected behavior if either differs."))
        return (("已确认的必验范围通过。结论仅适用于本轮列出的行为与环境。" if zh else
                 "All required checks passed for the agreed scope. This conclusion applies only to the listed behavior and environment."),
                "项目负责人确认交付范围，保留未评估事项。" if zh else
                "Owner · Confirm whether the checked scope is sufficient for your intended delivery.")
    if view.get("status") == "AWAITING_EVIDENCE" and not view.get("missionHandoff"):
        return (("已确定检查方案，尚无正式回执。请先确认检查是否已经运行。" if zh else
                 "The check is ready for review. No formal receipt confirms whether it has run."),
                "Poochon · " + evidence_first(zh))
    if view.get("scopedVerdict") == "PASS" or any(r["status"] == "PASS" for r in rows):
        return (("已核对的部分符合预期。完整范围或其余必要证据仍待确认。" if zh else
                 "The checked behavior matched the expectation. The full scope or remaining evidence still needs review."),
                "Poochon · 核实未覆盖的要求及原对照，保留已通过部分。" if zh else standard)
    return (("当前还没有可用于交付的独立结论。请查看下方仍缺的依据。" if zh else
             "There is no independent result for delivery yet. Review what is still missing below."),
            "Poochon · 根据已有授权和原要求，继续核对缺失的计划或证据。" if zh else standard)


def _decision_limits(projection, zh):
    """Only current, admitted limits. Keep the complete statement under its case."""
    notes = []
    for row in sorted(projection.get("obligations", []), key=_attention):
        if not row.get("required") or row["status"] not in ("PASS", "FAIL"):
            continue
        for record in _quality_admitted(row):
            limit = _handoff_safe(record.get("restrictions"))
            if limit:
                notes.append((_case_name(row), limit))
    if not notes:
        return ""
    label = "查看核验限制" if zh else "Verification limits"
    # A short lead can hide the exception in the following sentence. Prefer
    # the qualified statement and keep each reviewer's exact wording.
    leads = []
    for _, note in notes:
        sentences = re.split(r"(?<=[。！？])|(?<=[.!?])\s+", note, maxsplit=2)
        first = sentences[0]
        if len(sentences) > 1 and re.search(r"但|不过|然而|\b(?:but|however|except)\b", sentences[1], re.I):
            first += (" " if not zh else "") + sentences[1]
        # Keep examples and their technical identifiers in the expanded note.
        lead = re.split(r"[,，]\s*(?:例如|比如|for example\b|e\.g\.)", first, maxsplit=1, flags=re.I)[0]
        if lead and lead != first:
            first = lead + "…"
        if first not in leads:
            leads.append(first)
    if len(leads) <= 2 and sum(map(len, leads)) <= (96 if zh else 145):
        label += " · " + " ".join(leads)
    return ('<details class="compact"><summary>' + escape(label) + '</summary>'
            + _quality_list([f"{case} · {limit}" for case, limit in notes]) + '</details>')


def _reader_summary(view, projection, context, topic, execution_status, zh):
    verdict = view.get("verdict")
    scope = projection.get("scope") or projection.get("declaredRequired")
    mode = (projection.get("professional") or {}).get("strategy")
    decision = {"PASS":("通过","Passed"),"FAIL":("不通过","Failed"),
                "PARTIAL":("部分通过","Partially verified")}.get(verdict, ("尚未验证","Not verified"))[not zh]
    reason, action = _reason_and_next(view, projection, context, zh)
    recommend = _current_release_recommendation(view, scope)
    if zh:
        recommend = ("本次专项检查通过，未评估整体发布。" if mode == "FOCUSED" else "仅限已验范围，交付由业务负责人决定。") if verdict == "PASS" else (
            "暂缓交付，先排除已确认的失败。" if verdict == "FAIL" else "目前缺少足够的交付依据，暂不建议放行。")
    elif mode == "FOCUSED" and verdict == "PASS":
        recommend = "This focused check passed. Wider release readiness was not assessed."
    if verdict == "FAIL":
        if any(r.get("required") and r["status"] == "FAIL" and not _open_finding(r, projection.get("findings", []))
               for r in projection.get("obligations", [])):
            recommend = ("暂缓交付，先查明未通过的原因，确认处理方式后按原判据复验。" if zh else
                         "Hold release. Establish the cause of each failure before assigning a repair or retest.")
        recommend = _conflict_release_recommendation(view, zh) or recommend
    optional = [r for r in projection.get("obligations", [])
                if r.get("scopeStatus") == "OPTIONAL" and r["status"] == "FAIL"]
    if optional:
        names = " · ".join(escape(_case_dimensions(r)[0]) + " " + _short(_case_key(r) + " " + _case_name(r), 65)
                           for r in sorted(optional, key=_attention))
        reason += (f" 可选项未通过，单独披露 · {names}。" if zh else f" Optional checks failed · {names}.")
        if any(_case_dimensions(r)[0] not in ("P1", "P2") for r in optional):
            recommend = ("暂缓发布，先评估高风险或尚未分级的可选失败。" if zh else
                         "Hold release pending assessment of the high-risk or unclassified optional failures.")
        if verdict == "PASS":
            action = ("负责人评估可选失败的业务影响，Poochon 复核相关证据。" if zh else
                      "Owner · Assess the optional failures. Poochon should recheck the affected evidence.")
    extra = view.get("pendingExtensions")
    if extra:
        labels = " · ".join(_short(r["obligation"]["label"], 65) for r in extra)
        reason += (f" 仍待核验的补测 · {labels}。" if zh else f" Pending additional checks · {labels}.")
        if not evidence_recovery(view) and verdict != "FAIL" and view.get("status") == "INDEPENDENT_COMPARISON":
            action = "Poochon · " + pending_guidance(view, zh)
    audit = ('<details class="compact"><summary>' + ("状态与观测明细" if zh else "Execution and observation details")
             + '</summary><div class="summary-facts">'
             + f'<p><strong>{"执行状态" if zh else "Execution"}</strong>{_reader_state(execution_status, zh, code=True)}</p>'
             + f'<p><strong>{"业务验收" if zh else "Business acceptance"}</strong>{_reader_state(view.get("acceptance"), zh, code=True)}</p>'
             + _current_result_counts(view, projection, zh) + '</div>'
             + ("" if zh else f"<p>{_current_text(_quality_next(view, context))}</p>") + '</details>')
    labels = ("本轮主题", "测试结论", "发布建议", "下一步") if zh else ("Business topic", "Overall verdict", "Release recommendation", "Next step")
    findings = {r["id"]: r["state"] for r in projection.get("findings", [])}
    confirmed = sum(s in ("RESOLVED","OPEN") for s in findings.values())
    repaired = sum(s == "RESOLVED" for s in findings.values())
    headline = (f"历史确认 {confirmed} 个缺陷，已复验修复 {repaired} 个。" if zh else
                f"{confirmed} confirmed findings on record, {repaired} resolved on retest.") if confirmed else ""
    confirmed_again = sum(r.get("recurrenceStatus") == "CONFIRMED" for r in projection.get("findings", []))
    to_review = sum(bool(r.get("pendingFailurePins")) for r in projection.get("findings", []))
    if to_review:
        headline += (f" 其中 {to_review} 个有新失败待核对根因。" if zh else
                     f" {to_review} have later failures pending cause review.")
    stale = sum(r.get("state") == "RESOLVED" and r.get("currentApplicability") != "APPLICABLE"
                for r in projection.get("findings", []))
    if stale:
        headline += (f" {stale} 个历史修复需要核实对当前版本的适用性。" if zh else
                     f" Recheck applicability of {stale} historical repairs to this revision.")
    if confirmed_again:
        headline += f"已独立确认 {confirmed_again} 个缺陷复发。" if zh else f" Confirmed recurrences · {confirmed_again}."
    version = (view.get("candidate") or {}).get("commit") or ""
    revision = ""
    if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", version):
        revision = (" · 版本 " if zh else " · Revision ") + version[:8]
    return ('<section class="summary">' + (f'<p class="case-meta"><b>{labels[0]}</b> · {_short(topic)}{revision}</p>' if topic else "")
            + f'<h2 class="case-meta">{labels[1]}</h2><p class="verdict {_QUALITY_STATES.get(verdict, (None, "pending"))[1]}">{decision}</p>'
            + f'<p>{reason}</p>' + (f'<p>{headline}</p>' if headline else '')
            + _data_highlights(projection, zh)
            + _decision_limits(projection, zh) + _case_summary(projection, zh) + audit
            + f'<div class="next"><h3>{labels[2]}</h3><p>{recommend}</p><h3>{labels[3]}</h3><p>{action}</p></div>'
            + _failure_record_summary(view, projection, zh) + '</section>')


def _case_key(row):
    return (row.get("case") or {}).get("id") or row["id"]


def _method_label(name, zh):
    if zh:
        return {"SINGLE_EXECUTION": "单次执行与独立读回", "INDEPENDENT_READBACK": "独立读回",
                "CONTROLLED_COMPARISON": "受控对照", "STATE_INVARIANT": "状态不变量",
                "BUSINESS_JOURNEY": "业务旅程", "CROSS_SURFACE": "多入口一致性",
                "SEMANTIC_REVIEW": "语义评审"}.get(name, name)
    return name.replace("_", " ").title()


def _case_prose(row, zh):
    definition = row.get("definition")
    if not definition:
        return ""
    method = definition["method"]
    labels = (("业务场景", "案例版本", "测试目的", "测试数据", "预期结果", "专业方法", "选用依据", "需求", "核心风险", "现有执行资产")
              if zh else ("Business case", "Definition version", "Purpose", "Data", "Expected outcome",
                          "Method", "Why this method", "Requirements", "Critical risks", "Existing test reference"))
    values = (definition["businessTitle"], str(definition["version"]), definition["purpose"], definition["data"],
              definition["expected"], _method_label(method["name"], zh), method["reason"],
              ", ".join(definition["requirementIds"]), ", ".join(definition["coreRiskIds"]), definition.get("executableRef"))
    return facts(*[(key, _current_text(value)) for key, value in zip(labels, values) if value])


def _current_case_receipts(case):
    """Match the execution record separately from the reviewer's admission decision."""
    return {r['pin'] for r in case.get('receipts', []) if r.get('pin') and case.get('challenge')
            and r.get('challenge') == case['challenge'] and r.get('candidate') == case.get('target')
            and r.get('revision') == case.get('revision')}


def _case_evidence_summary(projection, zh):
    rows = projection["obligations"]
    selected = [r for r in rows if r.get("scopeStatus") in ("REQUIRED", "OPTIONAL")]
    definitions = sum(bool(r.get("definition")) for r in rows)
    executions = [_current_case_receipts(r) for r in selected]
    pins = set().union(*executions)
    earlier = {r["pin"] for case in [*projection.get("history", []), *rows] for r in case.get("receipts", [])
               if r.get("checks") and r.get("pin") and r["pin"] not in pins}
    recorded = sum(map(bool, executions))
    admitted = sum(bool(_quality_admitted(r)) for r in selected)
    if definitions:
        defined = f"已登记结构化案例定义 {definitions}" if zh else f"Structured case definitions on file {definitions}"
    else:
        defined = "未提供结构化案例定义" if zh else "Structured case definitions unavailable"
    return (f"{defined} · 选入必验或可选 {len(selected)} · 有本轮执行回执 {recorded} · 有已接纳证据 {admitted}。"
            f"另读回 {len(earlier)} 份早期结果。"
            if zh else f"{defined} · Required or optional {len(selected)} · With current execution receipts {recorded} · "
            f"With admitted evidence {admitted}. Earlier result receipts read back separately {len(earlier)}.")


def _current_finding_impact(confirmed, rows, zh):
    # A historical finding or a failed assertion alone cannot establish present harm.
    failures = {r["pin"] for row in rows if row.get("reason") == "ADMITTED_FAILURE"
                for r in _quality_admitted(row) if r.get("pin") and r.get("decision") == "FAIL"}
    opened = [f["title"] for f in confirmed if f["state"] == "OPEN"
              and (f.get("recurrences") or [{}])[-1].get("failure", f.get("receipt")) in failures]
    repairs = [f["title"] for f in confirmed if f["state"] == "RESOLVED"
               and f.get("currentApplicability") == "APPLICABLE"]
    for titles, label in ((opened, "本版已确认未解决" if zh else "Confirmed open on this revision"),
                          (repairs, "本版复验修复" if zh else "Repairs verified on this revision")):
        if titles:
            yield f"{label} {len(titles)} · " + " · ".join(titles[:2])[:185]


def _contribution(view, projection, zh):
    rows = projection.get("obligations", [])
    findings = {item["id"]: item for item in projection.get("findings", [])}
    confirmed = [r for r in findings.values() if r["state"] in ("OPEN","RESOLVED")]
    scope = projection.get("scope")
    bound = (scope or {}).get("candidateBound") is True
    accepted = [r for r in rows if (bound or not scope) and r["status"] in ("PASS", "FAIL")
                and any(proof.get("decision") == r["status"] for proof in _quality_admitted(r))]
    items = list(_current_finding_impact(confirmed, rows, zh)) if bound else []
    if any(f.get("recurrenceStatus") == "NEEDS_REVIEW" for f in confirmed):
        items.append("新的失败证据已保留，是否属于相同根因还需独立复核。" if zh else
                     "New failure evidence is retained. The reviewer still needs to establish whether the root cause matches.")
    if any(f.get("unverifiedRepairReceipt") for f in findings.values()):
        items.append("曾有修复回执，但原件无法核实。请先恢复原始证据。" if zh else
                     "A repair was recorded but the original cannot be verified. Restore the original evidence first.")
    if any(f.get("currentApplicability") == "UNKNOWN" for f in confirmed if f["state"] == "RESOLVED"):
        items.append("历史修复仍有记录，但新版本或当前时点仍需验证。" if zh else
                         "The repair remains on record. Its applicability now needs verification.")
    if accepted:
        items.append(("已独立核查 · " if zh else "Independently checked ")
                     + ("、" if zh else " · ").join(_case_name(r)[:82] for r in sorted(accepted, key=_attention)[:2]))
    elif not scope and view.get("checks") and (view.get("comparisonIntegrity") or {}).get("status") == "VERIFIED":
        items.append("独立比对了原对照与变体的实际观测，详见下方差异。" if zh else
                     "The independent comparison checked the original and changed behavior. See observations below.")
    included = [r for r in rows if not scope or bound and r.get("scopeStatus") in ("REQUIRED", "OPTIONAL")]
    selected = next((r for r in sorted(accepted or included, key=_attention) if r.get("definition")), None)
    if selected:
        method = selected["definition"]["method"]
        label = ("核验方法" if zh else "Method used") if accepted else ("计划方法" if zh else "Planned method")
        items.append(f'{label} · {_method_label(method["name"], zh)} · {method["reason"]}')
    elif not accepted and included:
        items.append(("关键待查范围包括" if zh else "Still to verify ")
                     + ("、" if zh else " · ").join(_case_name(r)[:82] for r in sorted(included, key=_attention)[:2]))
    if accepted:
        reviewed = {item["title"] for item in (projection.get("professional") or {}).get("coreRisks", {}).get("items", [])
                    if item.get("status") in ("PASS","FAIL") and item.get("title")}
        if reviewed:
            items.append(("独立核查的风险包括" if zh else "Risks assessed · ") + " · ".join(sorted(reviewed)[:2])[:180])
        unverified = [r for r in rows if r.get("required") and r["status"] not in ("PASS","FAIL")]
        if unverified:
            items.append(("仍缺少结论的必验项包括" if zh else "Still unverified · ") + _case_name(sorted(unverified, key=_attention)[0])[:100])
    if not items:
        items.append("本版尚无可核实的独立结论。" if zh else "No verified independent conclusion for this revision yet.")
    counts = f'<p>{_case_evidence_summary(projection, zh)}</p>' if bound else ""
    baseline = ("同版本开发自测基线未知。无法确定额外设计了多少案例、实际多执行了多少案例或新确认了多少缺陷。"
                if zh else "Developer self-test baseline for this revision is unknown. Additional cases designed, "
                "additional cases executed and newly confirmed defects are all unknown.")
    return ('<section><h2>' + ("Poochon 增量价值" if zh else "Poochon Added Value") + '</h2>'
            + _quality_list(items[:4]) + counts + '<p class="case-meta">' + baseline + '</p></section>')


def _handoff_safe(value):
    """Keep copied instructions useful without carrying local paths or credentials."""
    if value is None:
        return ""
    value = " ".join(str(value).split())
    value = re.sub(r"(?i)\b(api[_-]?key|access[_-]?token|secret|password|authorization)\s*[:=]\s*\S+",
                   r"\1=[redacted]", value)
    value = re.sub(r"(?:/Users/|/home/|/private/|/tmp/)[^\s,;]+", "[private path]", value)
    value = re.sub(r"https?://[^\s,;]+", "[link omitted]", value)
    value = re.sub(r"\b[a-fA-F0-9]{40,}\b", lambda match: match.group()[:16] + "…", value)
    return value


def _handoff_receipt(row):
    """Use only the admitted receipt bound to this case and current revision."""
    return next((receipt for receipt in reversed(_quality_admitted(row))
                 if receipt.get("revision") in (None, row.get("revision"))
                 and receipt.get("candidate", row.get("target")) == row.get("target")), None)


def _open_finding(row, findings):
    receipt = _handoff_receipt(row)
    if not receipt or receipt.get("decision") != "FAIL":
        return None
    return next((item for item in findings if item.get("caseId") == _case_key(row)
                 and item.get("state") == "OPEN" and
                 (item.get("recurrences") or [{}])[-1].get("failure", item.get("receipt")) == receipt.get("pin")), None)


def _handoff_case(row, findings, zh):
    definition = row.get("definition") or {}
    receipt = _handoff_receipt(row)
    finding = _open_finding(row, findings)
    priority = definition.get("priority") or _case_dimensions(row)[0]
    case_id = _handoff_safe(_case_key(row))
    title = _handoff_safe(_case_name(row))
    status = _handoff_safe(row.get("status"))
    if status == "NOT_RUN":
        status = _case_result_label(status, zh)
    version = definition.get("version") or row.get("revision") or "?"
    scope_version = row.get("scopeRevision") or "?"
    defect = _handoff_safe(finding.get("id")) if finding else ("未登记" if zh else "not recorded")
    expected = _handoff_safe(definition.get("expected") or row.get("scopeReason") or row.get("objective"))
    scope = _handoff_safe(row.get("scope") or row.get("scopeReason"))
    risk = _handoff_safe(row.get("risk") or definition.get("purpose") or row.get("scopeReason"))
    failed = [check for check in (receipt or {}).get("checks", []) if check.get("status") == "FAIL"]
    measured = "; ".join(f'{_handoff_safe(_check_name(check.get("name"), zh))}: '
                         f'{"预期" if zh else "expected"} {_handoff_safe(check.get("expected"))}, '
                         f'{"实际" if zh else "actual"} {_handoff_safe(check.get("actual"))}'
                         for check in failed)
    deviation = _handoff_safe((receipt or {}).get("review"))
    if measured:
        deviation = measured + ("；" if zh else "; ") + deviation
    if not deviation:
        deviation = ("尚无可核实的实际偏差" if zh else "No verifiable measured deviation yet")
    evidence = []
    if receipt:
        pin = receipt.get("pin", "")
        if pin:
            evidence.append(("回执" if zh else "receipt") + " " + _handoff_safe(pin[:16]) + " (SHA-256 prefix)")
        for item in receipt.get("evidence", [])[:2]:
            path = item.get("path", "")
            locator = "host/" + path.split("/host/", 1)[1] if "/host/" in path else path.rsplit("/", 1)[-1]
            evidence.append(_handoff_safe(locator) + " · SHA-256 " + _handoff_safe(item.get("sha256", "")[:16]) + "…")
    if not evidence:
        evidence.append("UNKNOWN")
    head = f"{case_id} · {title} · {priority} · {'案例版本' if zh else 'case version'} {version} · {'范围版本' if zh else 'scope version'} {scope_version} · {status} · {'缺陷' if zh else 'defect'} {defect}"
    if zh:
        return (f"{head}\n范围：{scope or 'UNKNOWN'}\n原独立预期：{expected or 'UNKNOWN'}\n实际偏差：{deviation}\n业务影响：{risk or 'UNKNOWN'}"
                f"\n证据定位：{'；'.join(evidence)}\n完成标准：{expected or '维持未验证，取得原判据后再判断'}；保留原独立判据与范围，按同一候选绑定复验。")
    return (f"{head}\nScope: {scope or 'UNKNOWN'}\nOriginal expectation: {expected or 'UNKNOWN'}\nActual deviation: {deviation}\nBusiness impact: {risk or 'UNKNOWN'}"
            f"\nEvidence locator: {'; '.join(evidence)}\nSuccess criteria: {expected or 'Remain unverified until the original criteria are available'}; retain the original independent criteria and scope for candidate-bound retest.")


def _instructions(projection, zh, view=None):
    view = view or {}
    rows = sorted(projection.get("obligations", []), key=_attention)
    pending = [row for row in rows if row.get("required") and row.get("status") not in ("PASS", "NOT_APPLICABLE", "DEFERRED")]
    findings = projection.get("findings") or []
    current_candidate = view.get("candidate") or projection.get("candidate") or {}
    candidate = current_candidate.get("commit", "")
    project = view.get("projectRef") or ""
    if isinstance(project, dict):
        project = project.get("digest") or project.get("sha256") or project.get("id") or ""
    project = _handoff_safe(str(project)[:16]) if project else ("当前隔离项目" if zh else "current isolated project")
    mission = _handoff_safe(view.get("mission") or "UNKNOWN")
    # Keep the complete identifier in the copy payload and the folded audit.
    short_mission = mission[:15] + "…" if len(mission) > 18 else mission
    target = _handoff_safe(candidate[:12]) if candidate else "UNKNOWN"
    context = (f"Mission {short_mission} · 项目 {project} · 候选 {target} · 当前任务的正式案例；以下只引用已登记的本地证据。" if zh else
               f"Mission {short_mission} · Project {project} · Candidate {target} · registered cases in this task; only admitted local evidence is cited below.")

    def production(row):
        return (row.get("environment") or (row.get("evidencePolicy") or {}).get("environment")) == "PRODUCTION"

    def task(role, key, lines, records):
        priority = _case_dimensions(records[0])[0] if records else ("未分级" if zh else "Unrated")
        title = {"codex": ("复制修复任务", "Copy fix instructions"), "poochon": ("复制复验任务", "Copy remaining QA instructions"),
                 "user": ("复制待确认事项", "Copy decisions")}[key][not zh]
        instruction = "\n\n".join(lines)
        return (f'<article class="action-handoff" data-handoff-role="{key}"><h3>{role} · {escape(priority)}</h3>'
                + f'<p class="task" id="handoff-{key}" tabindex="0">{escape(instruction)}</p>'
                + f'<button type="button" class="copy-task" data-copy-target="handoff-{key}" data-mission="{escape(mission)}" aria-label="{title} · {role}">{title}</button>'
                + '<span class="copy-feedback" role="status" aria-live="polite"></span></article>')

    work = []
    failures = [row for row in pending if row.get("status") == "FAIL" and row.get("reason") == "ADMITTED_FAILURE"
                and row.get("environment") == "ISOLATED" and _handoff_receipt(row)
                and row.get("target") == current_candidate
                and _open_finding(row, findings)]
    if failures:
        host = _host_name(view)
        intro = (f"{host}：仅在已授权本地范围定位和修复以下已接纳的当前失败。不要把过期、缺证、等待、已解决或权限事项当作代码修复。" if zh else
                 f"{host}: diagnose and fix only the admitted current failures within authorized local scope. Do not treat stale, absent, waiting, resolved or authority cases as code fixes.")
        footer = ("提交修复候选及针对原失败的回归证据给 Poochon 独立复验；不执行生产操作。" if zh else
                  "Return the repair candidate and regression evidence for independent retest by Poochon. No production actions.")
        work.append(task(host, "codex", [context, intro] + [_handoff_case(row, findings, zh) for row in failures] + [footer], failures))
    extra = view.get("pendingExtensions") or []
    if pending or extra:
        intro = ("$poochon：按以下各案原独立判据继续当前 Mission。先核未归因的失败，区分产品、测试、环境及证据问题。确认产品根因后按失败回执登记一次，再绑定修复候选独立复验；未验证项先核原件、时效、身份及授权，缺项保持原状态。" if zh else
                 "$poochon: continue this Mission against each original independent criterion. First classify unexplained failures. Register each confirmed product cause once against its receipt and independently retest the repair. Check originals, freshness, identity and authority for unverified cases, retaining their status when evidence is absent.")
        if _host_name(view) == "Claude Code":
            intro = intro.replace("$poochon", "/poochon:poochon", 1)
        footer = ("逐案返回独立结论、原始证据及剩余缺口；不降低原冻结判据，不执行生产操作。" if zh else
                  "Return an independent conclusion, original evidence and remaining gap for each case. Preserve the original frozen criteria. No production actions.")
        notes = [_handoff_case(row, findings, zh) for row in pending]
        if extra:
            notes.append(pending_guidance(view, zh))
            for item in extra:
                label = _handoff_safe(item["obligation"]["label"])
                notes.append(f"{label} · {item['id']} · {item['challenge']}")
        work.append(task("Poochon", "poochon", [context, intro] + notes + [footer], pending))
    held = [row for row in pending if production(row)]
    if held:
        keys = ", ".join(_handoff_safe(_case_key(row)) for row in held)
        intro = (f"你：{keys} 需先核已有操作、合法授权及独立只读主体；条件未满足保持阻塞，不重复写入，不执行生产操作。" if zh else
                 f"You: {keys} require confirmation of prior operations, valid authority and an independent read-only reader. Keep blocked until established. Do not repeat writes. No production actions.")
        work.append(task("你" if zh else "You", "user", [context, intro], held))
    if not work:
        return ""
    hint = ("可一键复制；若浏览器拒绝剪贴板，请选中正文手动复制。交接不增加权限。" if zh else
            "Use Copy; if clipboard access is denied, select the text manually. This handoff grants no new authority.")
    return '<section><h2>' + ("谁来处理" if zh else "Who acts next") + '</h2><p class="case-meta">' + hint + '</p>' + "".join(work) + '</section>'


def _selection_reasons(projection, zh):
    """Explain the registered scope and current evidence without re-deciding it."""
    scope = projection.get("scope") or {}
    if not scope:
        return ""
    if scope.get("candidateBound") is not True:
        return "<p>" + ("仅有旧范围。请先核对本次变化并绑定新候选。" if zh else
                        "Earlier scope only. Review the change and bind the current revision first.") + "</p>"
    lines = ["<h3>" + ("本次影响与回归选择" if zh else "Change impact and regression choices") + "</h3>",
             "<p>" + _current_text(scope.get("reason")) + "</p>"]
    reasons = []
    for row in projection.get("obligations", []):
        label = {"DEFERRED": ("已延期", "Deferred"), "NOT_APPLICABLE": ("不适用", "Not applicable"),
                 "OPTIONAL": ("可选", "Optional")}.get(row.get("scopeStatus"), ("必验", "Required"))
        if row.get("scopeReason"):
            reasons.append(" · ".join((label[not zh], _case_key(row), row["scopeReason"])))
    if reasons:
        lines.append("<details><summary>" + ("选测与排除依据" if zh else "Reasons for inclusion or exclusion")
                     + "</summary>" + _quality_list(reasons) + "</details>")
    return "".join(lines)


def _evidence_limits(projection, zh):
    lines = []
    for row in projection.get("obligations", []):
        if not row.get("challenge"):
            continue
        age = (row.get("evidencePolicy") or {}).get("maxAgeSeconds")
        if not age:
            continue
        if _quality_admitted(row):
            state = "本轮有效证据" if zh else "Current evidence"
        elif row.get("reason") == "EVIDENCE_EXPIRED":
            state = "证据过期，需重新验证" if zh else "Evidence expired. Verify again"
        elif row.get("reason") == "EVIDENCE_CLOCK_SKEW":
            state = "观察时间在当前设备时间之后，先核时钟" if zh else "Observation is in the future on this device. Check clocks first"
        elif row.get("reason") == "EVIDENCE_INVALIDATED":
            state = "原件无法核对，先恢复证据" if zh else "Evidence invalidated. Recover originals first"
        else:
            state = "没有当前接纳证据" if zh else "No current evidence"
        limit = f"证据时限 {age} 秒" if zh else f"Evidence limit {age} s"
        lines.append(f"{state} · {_case_key(row)} · {limit}")
    if not lines:
        return ""
    return ("<details><summary>" + ("证据有效范围" if zh else "Evidence limits") + "</summary><p>"
            + ("时限从实际观察起算。测试脚本不变也不能证明新版本或新环境有效。" if zh else
               "Age starts at observation. An unchanged test file cannot verify a new build or environment.")
            + "</p>" + _quality_list(lines) + "</details>")


def _professional_process(projection, zh):
    profile = projection.get("professional", {})
    rows = projection.get("obligations", [])
    mode = {"FOCUSED":("专项验证","Focused verification"),"CHANGE":("变更验收","Change assurance"),
            "RELEASE":("发布验收","Release assurance")}.get(profile.get("strategy"), ("未记录","Unknown"))[not zh]
    title = "风险与测试策略" if zh else "Risk and test strategy"
    lines = [f'<section><h2>{title} · {mode}</h2>']
    lines.append(_selection_reasons(projection, zh))
    for kind, label in (("requirements","需求" if zh else "Requirements"),("coreRisks","核心风险" if zh else "Critical risks")):
        inventory = profile.get(kind, {})
        status = _metric(inventory, "verificationCoverage")
        if zh:
            status = {"Unknown":"未知","N/A":"不适用"}.get(status, status)
        description = label + " · " + status
        if kind == 'requirements':
            rate = _metric(inventory, "designCoverage")
            description += (" · 设计覆盖 " + ("未知" if rate == "Unknown" else rate) if zh else " · Design coverage " + rate)
        lines.append(f'<h3>{description}</h3>')
        if kind == "requirements" and inventory.get("items"):
            lines.append('<p>设计覆盖只计入已事前登记失败及阻塞条件的完整方案。执行判据单独冻结，可以支持验证，但不能补记这些条件。</p>' if zh else
                         '<p>Design coverage requires registered failure and blocking criteria. An execution freeze can support a result without satisfying this separate design requirement.</p>')
        if inventory.get("emptyReason"):
            lines.append('<p>' + _current_text(inventory["emptyReason"]) + '</p>')
        lines.append('<details><summary>' + ("关联案例及结论" if zh else "Case mapping and outcomes") + '</summary>' + _quality_list([f'{entry["id"]} · {entry["title"]} · {_case_result_label(entry["status"], True) if zh else entry["status"]} · '
                                   + (_case_links(entry) or ("未关联必验案例" if zh else "No required case mapped"))
                                   for entry in inventory.get("items", [])]) + '</details>')
    chosen = []
    for row in rows:
        definition = row.get("definition") or {}
        method = definition.get("method")
        if method:
            outcome = _case_result_label(row["status"], zh)
            method_name = (_QUALITY_OBLIGATION_LABELS.get(method["name"], method["name"]) if zh
                           else method["name"].replace("_", " ").title())
            chosen.append(f'{_case_key(row)} · {method_name} · {method["reason"]} · {outcome}')
    if chosen:
        lines.append('<details><summary>' + ("选择依据及结果" if zh else "Methods, rationale and outcome") + '</summary>' + _quality_list(chosen) + '</details>')
    lines.append(_evidence_limits(projection, zh))
    if rows:
        frozen = sum(bool(row.get("challenge") or row.get("planFreeze")) for row in rows)
        admitted = sum(bool(_quality_admitted(row)) for row in rows)
        lines.append(f'<p>已冻结判据 {frozen} 项，当前有正式证据 {admitted} 项。单独的设计交叉评审和跨任务复用数量未知。</p>' if zh else
                     f'<p>{frozen} cases have frozen criteria. {admitted} have admitted evidence. Separate design cross-review and cross-task reuse counts are unknown.</p>')
    return "".join(lines) + '</section>'


def _process_summary(view, projection, zh):
    design = view.get("designReceipt") or {}
    remote = design.get("source") == "REMOTE_QI"
    actual = sum(len(_quality_admitted(r)) for r in projection.get("obligations", []))
    timings = {item["label"]:item["value"] for item in view.get("processTiming", []) if item.get("label") and "value" in item}
    rows = []
    if remote:
        count = len(design.get("uses") or [])
        rows.append(("Private QI", (f"沿用原设计中记录的 {count} 项方法建议。是否增加检出需对照证据。" if zh else
                                   f"The design receipt identifies {count} method references. Their incremental value needs a baseline.")))
    if actual:
        rows.append(("宿主与独立评审" if zh else "Host and independent reviewer",
                    (f"当前有 {actual} 份已接纳的执行与核验记录。" if zh else f"{actual} current execution and review receipts were admitted.")))
    if projection.get("scope"):
        rows.append(("Poochon", "按原判据核对当前版本与证据。过期的通过记录只保留在历史中。" if zh else
                     "Checked the registered criteria against current evidence. Expired passes remain historical."))
    for key, title, unit in (("Total native host execution","宿主执行合计","s"),
                             ("Total independent rerun or readback","独立复跑或读回","s"),
                             ("Remote QI requests for this report","本次报告新请求",""),
                             ("Actual cost","任务实际费用","USD")):
        if key in timings or key == "Actual cost":
            rows.append((title if zh else key, (metric(timings[key], " "+unit) if key in timings else ("未知" if zh else "Unknown"))))
    if not rows:
        return ""
    return '<section><h2>' + ("工作分工与用量" if zh else "Contributions and cost") + '</h2>' + facts(*rows) + '</section>'



def _current_business_cases(projection, zh=False):
    rows = projection.get("obligations", [])
    declared = projection.get("declaredRequired")
    if not rows and declared is None:
        return ('<section><h2>验收范围</h2><p>完整验收范围待确认。</p></section>' if zh else
                '<section><h2>Acceptance scope</h2><p>Full acceptance scope is unconfirmed.</p></section>')

    required_rows = [row for row in rows if row.get("required") is True]
    counts = [(label[0 if zh else 1], sum(row.get("status") == state for row in rows)) for state, label in (
        ("PASS", ("通过", "passed")), ("FAIL", ("失败", "failed")), ("BLOCKED", ("阻塞", "blocked")), ("NOT_VERIFIED", ("未验证", "not verified")),
        ("NOT_RUN", ("无执行回执", "without execution receipts")), ("DEFERRED", ("延后", "deferred")), ("NOT_APPLICABLE", ("不适用", "not applicable")))]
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
    required = len(declared) if declared is not None else ("待确认" if zh else "Unconfirmed")
    remaining = _quality_list(pending + missing)
    extent = (("已记录本候选的必验范围。" if zh else "Required scope is recorded for the candidate.") if projection.get("openScope") is False
              else ("完整验收范围待确认。" if zh else "Full acceptance scope is unconfirmed."))
    deferred = _quality_list([_current_case_title(row) for row in rows if row.get("scopeStatus") == "DEFERRED"])
    assertions = [state for row in rows for _, _, _, state in _quality_assertions(row)]
    measured = sum(state != "NOT_VERIFIED" for state in assertions)
    coverage = (
        f'<section><h2>{"验收范围" if zh else "Acceptance scope"}</h2><p>{extent}</p><div class="coverage">'
        + f'<article><h3>{"业务义务" if zh else "Business obligations"}</h3>'
        + facts((("必验案例" if zh else "Required cases"), str(required)), (("已接纳证据的义务" if zh else "Obligations with admitted evidence"), str(admitted)))
        + f'</article><article><h3>{"当前案例" if zh else "Current cases"}</h3><p>{len(rows)} {"项" if zh else "listed"}</p><p>{cases or ("尚无案例结果。" if zh else "No case results recorded.")}</p></article>'
        + f'<article><h3>{"断言" if zh else "Assertions"}</h3><p>{measured} {"已实测" if zh else "measured"} / {len(assertions)} {"已冻结" if zh else "frozen"}</p>'
        + f'<p>{assertions.count("PASS")} {"通过" if zh else "passed"} · {assertions.count("FAIL")} {"失败" if zh else "failed"} · {assertions.count("CONFLICT")} {"冲突" if zh else "conflicted"}</p>'
        + '</article></div>'
        + (f'<h3>{"未完成必验案例" if zh else "Outstanding required cases"}</h3>{remaining}' if remaining else '')
        + (f'<h3>{"尚未登记计划的必验案例" if zh else "Required cases without a registered plan"}</h3>{_quality_list(missing)}' if missing else '')
        + (f'<h3>{"明确延后" if zh else "Explicitly deferred"}</h3>{deferred}' if deferred else '')
        + (facts((("范围版本" if zh else "Scope version"), _current_value(scope.get("revision"))),
                 (("范围依据" if zh else "Scope rationale"), _current_value(scope.get("reason")))) if scope else "")
        + '</section>'
    )
    cards, filters, rules = [], [], []
    dimensions = [_case_dimensions(r) for r in rows]
    labels = ("优先级", "结果", "类型") if zh else ("Priority", "Result", "Type")
    tokens = {}
    for index, name in enumerate(labels):
        options = []
        choices = {d[index] for d in dimensions}
        if index == 1 and projection.get("professional"):
            choices.update(("PASS", "FAIL"))
        for slot, value in enumerate(sorted(choices)):
            token = f"f{index}v{slot}"
            tokens[index, value] = token
            if index == 1:
                label = _case_result_label(value, zh)
            elif zh:
                label = _QUALITY_OBLIGATION_LABELS.get(value, "未知" if value == "Unknown" else value)
            else:
                label = value.replace("_", " ")
            options.append(f'<option value="{token}">{escape(label)}</option>')
            rules.append(f'.cases:has(option[value="{token}"]:checked) .case:not(.{token})' + '{display:none}')
        if len(options) > 1:
            filters.append(f'<label>{name}<select data-d="{index}"><option value="">{"全部" if zh else "All"}</option>' + "".join(options) + '</select></label>')
    for row in sorted(rows, key=_attention):
        bound = _quality_admitted(row)
        title, objective = (row.get("case") or {}).get("title"), row.get("objective")
        description = f'<p class="lines">{text(objective)}</p>' if title and objective and title != objective else ""
        state_label = _reader_state(row["status"], zh)
        detail = _current_case_metadata(row, zh)
        header = _current_case_status(row)
        if zh and row.get("definition"):
            label = {"PASS":"通过","FAIL":"不通过","NOT_RUN":_case_result_label("NOT_RUN", zh),"NOT_VERIFIED":"尚未验证",
                     "BLOCKED":"阻塞","DEFERRED":"延后","NOT_APPLICABLE":"不适用"}.get(row["status"],"未知")
            tone = _QUALITY_STATES.get(row["status"], (None, "pending"))[1]
            state_label = f'<span class="{tone}">{label}</span>'
            detail = ""
            boundary = {"ISOLATED":"本地隔离","PRODUCTION":"生产"}.get(row.get("environment"),"环境待确认")
            kind = {"REQUIRED":"必验","OPTIONAL":"可选","DEFERRED":"延后","NOT_APPLICABLE":"不适用"}.get(row.get("scopeStatus"),"待确认")
            header = f'<p>{kind} · {boundary}</p><details><summary>判定依据及依赖</summary>{_quality_obligation_status(row)}</details>'
        elif zh:
            header = _quality_obligation_status(row)
        conclusion = header + description + _case_prose(row, zh)
        if row.get("risk"):
            conclusion += '<p><b>' + ("风险" if zh else "Risk") + '</b> · ' + text(row["risk"]) + '</p>'
        if row.get("steps"):
            conclusion += '<h3>' + ("步骤" if zh else "Steps") + '</h3>' + _quality_list(row["steps"])
        if row.get("scopeStatus") in ("OPTIONAL", "REQUIRED") and not row.get("challenge"):
            conclusion += (('<p>测试计划已冻结，等待执行挑战。</p>' if zh else '<p>The test plan is frozen. The execution challenge is pending.</p>') if row.get("planFreeze")
                           else ('<p>测试计划等待独立评审冻结。</p>' if zh else '<p>The test plan is awaiting the independent reviewer’s freeze.</p>'))
        conclusion += _current_obligation_assertions(row, zh)
        notes = [r.get("restrictions") for r in bound if r.get("restrictions")]
        if notes:
            conclusion += ("<p>核验限制</p>" if zh else "<p>Evidence limits</p>") + _quality_list(list(dict.fromkeys(notes)))
        earlier = [r for r in projection.get("history", []) if r["id"] == row["id"]]
        if earlier or row.get("receipts") or row.get("prerequisites"):
            audit = _quality_obligation_plan(row, english=not zh) if row.get("challenge") or row.get("planFreeze") else ""
            audit += _quality_obligation_evidence(dict(row, receipts=bound), english=not zh, include_table=False)
            audit += ('<p>完整历史和原始证据见「质量过程」。</p>' if zh else
                      '<p>See Quality Process for the original evidence and prior versions.</p>')
            conclusion += '<details><summary>' + ("前置条件、证据与历史" if zh else "Prerequisites, evidence and history") + '</summary>' + audit + '</details>'
        priority, status, kind = _case_dimensions(row)
        classes = " ".join(tokens[i,value] for i,value in enumerate((priority,status,kind)))
        heading = _current_case_title(row) if not row.get("definition") else f"{_case_key(row)} · {_case_name(row)}"
        kind_label = _quality_obligation_label(kind) if zh else escape(kind)
        cards.append(f'<details class="case {classes}" id="report-case-{len(cards)}"><summary>{state_label} · {escape(heading)}'
                     + f'<small>{"未分级" if zh and priority=="Unknown" else escape(priority)} · {kind_label}</small></summary>{detail}{conclusion}</details>')
    if not cards:
        return coverage
    for values in sorted(set(dimensions)):
        relevant = [i for i in range(3) if i == 1 and projection.get("professional") or len({d[i] for d in dimensions}) > 1]
        match = "".join(f':has(select[data-d="{i}"] option:is([value=""],[value="{tokens[i,values[i]]}"]):checked)' for i in relevant)
        rules.append(".cases" + match + " .empty{display:none}")
    body = '<style>@media screen{' + "".join(rules) + '}</style><section class="cases"><h2>'
    body += ("全部案例" if zh else "Current acceptance cases") + '</h2>'
    matrix = []
    for priority in ("P00","P0","P1","P2","Unknown"):
        group = [state for rank,state,_ in dimensions if rank == priority]
        if group or (priority != "Unknown" and projection.get("professional")):
            results = " · ".join(f"{_case_result_label(key, zh)} {group.count(key)}" for key in
                                ("PASS","FAIL","BLOCKED","NOT_RUN","NOT_VERIFIED","DEFERRED","NOT_APPLICABLE") if key in group)
            rank_label = "未分级" if zh and priority == "Unknown" else priority
            matrix.append(f'<p><b>{rank_label} · {len(group)}</b> {results}</p>')
    body += '<details><summary>' + ("按风险分级" if zh else "Results by priority") + '</summary>' + "".join(matrix) + '</details>'
    body += '<div class="filters">' + "".join(filters) + '</div>' + "".join(cards)
    body += '<p class="empty">' + ("没有匹配项，请调整筛选。" if zh else "No match. Adjust your filters.") + '</p>'
    body += '</section>'
    return body + '<details><summary>' + ("范围及断言统计" if zh else "Scope and assertion counts") + '</summary>' + coverage + '</details>'



def _current_case_title(row):
    case = row.get("case") or {}
    identifier = case.get("id") or row.get("id", "")
    label = case.get("title") or row.get("objective")
    return f"{identifier} · {label}" if label and label != identifier else identifier


def _current_case_metadata(row, zh=False, *, include_target=False):
    if zh:
        return _quality_case_identity(row, include_target=include_target)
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
    if include_target and (row.get("target") or {}).get("commit"):
        detail.append(f'Candidate <span class="mono">{text(row["target"]["commit"])}</span>')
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


def _current_obligation_assertions(row, zh=False):
    items = []
    for name, expected, actual, state in _quality_assertions(row):
        actual_text = '<br>'.join(actual) or ("未实测" if zh else "Unmeasured")
        items.append(f'<tr><th scope="row">{text(name) if zh else escape(_observation_label(name))}</th>'
                     f'<td>{_current_value(expected)}</td><td>{actual_text}</td><td>{_reader_state(state, zh)}</td></tr>')
    return _current_assertion_table("".join(items), "断言" if zh else "Assertions", zh)


def _original_phrase(value):
    return value


_CURRENT_CHROME = {
    '完整性': 'Scope completeness',
    '已确认本候选义务的必验清单': 'Required scope confirmed for this candidate',
    '完整验收范围待确认': 'Full acceptance scope is unconfirmed',
    '已有独立范围记录': 'Independent scope recorded',
    '待确认': 'Unconfirmed',
    '明确延后': 'Deferred cases',
    '范围版本': 'Scope version',
    '候选绑定': 'Candidate binding',
    '本候选': 'This candidate',
    '早期候选': 'Earlier candidate',
    '见范围原件': 'See the original scope record',
    '业务义务裁决': 'Obligation verdict',
    '必验清单已列名、尚未登记计划': 'Required cases without a registered plan',
    '任务编号': 'Mission ID',
    '快照 SHA-256': 'Snapshot SHA-256',
    '当前质量裁决': 'Current quality verdict',
    '当前候选': 'Current candidate',
    '事前完整方案覆盖': 'Design coverage',
    '需求验证': 'Requirement verification',
    '需求满足': 'Requirements met',
    '核心风险验证': 'Core risk verification',
    '本轮登记范围': 'Registered scope',
    '完整方案要求预先登记失败及阻塞条件。单独冻结执行判据不补计设计覆盖。':
        'Design coverage requires failure and blocking criteria registered in advance. Freezing execution criteria alone does not count.',
    '本轮需求': 'Requirements',
    '核心风险': 'Core risks',
    '清单已确认': 'List confirmed',
    '范围待确认': 'Scope unconfirmed',
    '历史版本': 'Historical version',
    '执行步骤': 'Test steps',
    '业务义务': 'Business obligations',
    '暂无已冻结的业务义务。': 'No business obligations have been frozen.',
    '本地原件': 'Local originals',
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
    corrected = receipt.get("disposition") == "MEASUREMENT_ERROR"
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
    if corrected:
        detail[1:1] = [(("Recorded evidence state" if english else "记录的证据状态"), show_state(state, code=True)),
                       (("Current use" if english else "当前用途"),
                        ("Retained original. Excluded from current assertions by a measurement correction."
                         if english else "保留原记录。因测试测量更正，不计入当前断言。"))]
    if receipt.get("decision") == "FAIL":
        detail.append(("Failure classification" if english else "失败归因", _failure_type(receipt, not english)))
    if receipt.get("parameterRows"):
        detail.append(("Paired data" if english else "双份原件核对", _data_summary(receipt, not english)))
    if receipt.get("candidate"):
        detail.append((phrase("回执候选"), show_text(receipt["candidate"].get("commit"))))
    if receipt.get("revision"):
        detail.append((phrase("义务版本"), show_value(receipt["revision"])))
    if receipt.get("challenge"):
        detail.append((phrase("挑战摘要"), show_text(receipt["challenge"])))
    timeline = receipt.get("executionTimeline") or {}
    for key, role in (("primary", "Host execution" if english else "宿主执行"),
                      ("readback", "Independent readback or rerun" if english else "独立读回或复跑")):
        interval = timeline.get(key)
        if interval:
            started = show_text(interval.get("startedAt"))
            finished = show_text(interval.get("finishedAt"))
            period = f"{started} to {finished}" if english else f"{started} 至 {finished}"
            if "exitCode" in interval:
                period += (" · Exit code " if english else " · 退出码 ") + str(interval["exitCode"])
            detail.append((role, period))
    originals = _quality_list([source.get("sha256") for source in receipt.get("evidence", [])])
    checks = _quality_checks(receipt.get("checks"), english=english)
    source_label = "Original evidence SHA-256" if english else "证据原件 SHA-256"
    historical_label = ("Original measurements" if english else "原始测量") if corrected else (
        "Historical assertions" if english else "历史断言")
    heading = ("Original measurement receipt" if english else "原始测量回执") if corrected else show_state(label, code=True)
    return (f'<article><h3>{heading}</h3>{facts(*detail)}'
            + (f'<p>{source_label}</p>{originals}' if originals else "")
            + (f'<p class="pending">{historical_label}</p>{checks}' if historical and checks else checks) + "</article>")


def _quality_obligation_evidence(row, *, historical=False, english=False, include_table=True):
    admitted = _quality_admitted(row) if not historical else []
    contents = [_quality_receipt(receipt, historical=receipt not in admitted, english=english)
                for receipt in row.get("receipts", [])]
    if english:
        status = '<p class="pending">Historical version</p>' if historical else _current_case_status(row)
        checks = _current_obligation_assertions(row) if include_table and not historical else ""
        return status + checks + ("".join(contents) if contents else "<p>No execution receipts recorded.</p>")
    checks = _quality_assertion_table(row) if include_table and not historical else ""
    return (_quality_obligation_status(row, historical=historical) + checks
            + ("".join(contents) if contents else "<p>尚无执行凭据。</p>"))


def _measurement_corrections(projection, zh=False, *, evidence=False):
    corrections = [row for row in projection.get("measurementCorrections", [])
                   if row.get("kind") == "TEST_MEASUREMENT_ERROR"]
    if not corrections:
        return ""
    cases = {row["id"]: row for row in [*projection.get("history", []), *projection.get("obligations", [])]}
    states = {
        "APPLIED": ("本轮已生效", "Applied to current evidence"),
        "UNVERIFIED": ("待复核证据", "Evidence needs review"),
        "HISTORICAL": ("历史更正", "Historical correction"),
    }
    language = 0 if zh else 1
    applied = sum(row.get("status") == "APPLIED" for row in corrections)
    pending = sum(row.get("status") == "UNVERIFIED" for row in corrections)
    historical = sum(row.get("status") == "HISTORICAL" for row in corrections)
    heading = "测试测量更正" if zh else "Test measurement corrections"
    count = (f"本轮已生效 {applied} 项 · 待复核 {pending} 项 · 历史 {historical} 项" if zh else
             f"{applied} applied · {pending} awaiting review · {historical} historical")
    guide = ("下方回执保留首次失败和原始观测。" if zh else "The receipts below preserve the original failures and observations.") if evidence else (
        "首次失败及原始观测保留在「质量过程」和「执行证据」。" if zh else
        "See Quality Process or Execution Evidence for the original failures and observations.")
    entries = []
    show = text if zh else _current_text
    for row in corrections:
        case = cases.get(row.get("obligation"))
        name = f"{_case_key(case)} · {_case_name(case)}" if case else row.get("obligation")
        state = states.get(row.get("status"), ("状态待确认", "Status unconfirmed"))[language]
        note = ("本轮当前断言改以可采信证据计算，原失败回执仅供追溯。" if zh else
                "The original failure receipt remains available for review. Current assertions use eligible evidence.") if row.get("status") == "APPLIED" else ""
        entries.append(f'<details><summary>{show(name)} · {state}</summary>'
                       f'<p class="lines">{show(row.get("reason"))}</p>'
                       + (f'<p>{note}</p>' if note else '')
                       + facts((("受影响断言" if zh else "Affected assertions"), _quality_list([_check_name(name, zh) for name in row.get("assertions", [])])),
                               (("原失败回执" if zh else "Original failure receipt"), show(row.get("failure"))),
                               (("替代回执" if zh else "Replacement receipt"), show(row.get("replacement"))),
                               (("独立评审" if zh else "Independent reviewer"), show(row.get("reviewer"))),
                               (("登记时间" if zh else "Registered at"), show(row.get("registeredAt"))),
                               (("登记范围摘要" if zh else "Registration scope digest"), show(row.get("scopePin"))))
                       + '</details>')
    return f'<section><h2>{heading}</h2><p>{count}</p><p>{guide}</p>{"".join(entries)}</section>'


def _retained_case_failures(projection):
    current = projection.get("obligations", [])
    previous = projection.get("history", [])
    seen = {receipt["pin"] for row in current for receipt in _quality_admitted(row) if receipt.get("pin")}
    seen.update(receipt["pin"] for row in [*previous, *current] for receipt in row.get("receipts", [])
                if receipt.get("pin") and receipt.get("disposition") == "MEASUREMENT_ERROR")
    for row in [*previous, *current]:
        for receipt in row.get("receipts", []):
            pin = receipt.get("pin")
            if receipt.get("decision") != "FAIL" or receipt.get("disposition") == "MEASUREMENT_ERROR" or pin in seen:
                continue
            if pin:
                seen.add(pin)
            yield row, receipt


def _quality_historical_failures(projection, zh=False):
    cases = {row["id"]: row for row in projection.get("obligations", [])}
    entries = []
    for row, receipt in _retained_case_failures(projection):
        outcome = cases.get(row["id"], {}).get("status")
        consequence = (_reader_state(outcome, zh, code=True) if outcome else
                       ('<span class="pending">复验范围待确认</span>' if zh else '<span class="pending">Retest scope unconfirmed</span>'))
        revision = receipt.get("revision", row.get("revision"))
        candidate = receipt.get("candidate") or row.get("target") or {}
        entries.append(
            f'<article><h3>{_quality_case_heading(row)}</h3><p>{"历史失败 · 当前案例" if zh else "Historical failure · Current case"} {consequence}</p>'
            + facts((("原候选" if zh else "Original candidate"), text(candidate.get("commit"))),
                    (("原计划版本" if zh else "Original plan version"), _quality_value(revision)),
                    (("失败归因" if zh else "Failure classification"), _failure_type(receipt, zh)),
                    (("原独立评审" if zh else "Original independent review"), text(receipt.get("review")))) + '</article>'
        )
    return f'<section><h2>{"保留的历史失败" if zh else "Retained historical failures"}</h2>{"".join(entries)}</section>' if entries else ""


_FAILURE_TYPES = {
    "SUSPECTED_PRODUCT_DEFECT": ("产品风险待核实", "Suspected product defect"),
    "TEST_DESIGN_ERROR": ("测试设计问题", "Test design error"),
    "TEST_IMPLEMENTATION_ERROR": ("测试实现问题", "Test implementation error"),
    "TEST_MEASUREMENT_ERROR": ("测试量测问题", "Test measurement error"),
    "ENVIRONMENT_ERROR": ("环境问题", "Environment error"),
    "EVIDENCE_INSUFFICIENCY": ("证据不足", "Insufficient evidence"),
    "EVIDENCE_CONFLICT": ("证据冲突", "Conflicting evidence"),
    "REQUIREMENT_OR_ORACLE_CHANGE": ("需求或判据变化", "Requirement or expectation changed"),
    "UNCLASSIFIED": ("失败原因尚未正式登记", "Cause not formally registered"),
}


def _failure_type(receipt, zh):
    if receipt.get("disposition") == "MEASUREMENT_ERROR":
        key = "TEST_MEASUREMENT_ERROR"
    elif receipt.get("findingId"):
        return ("确认产品缺陷 " if zh else "Confirmed product defect ") + escape(receipt["findingId"])
    else:
        key = receipt.get("failureKind", "UNCLASSIFIED")
    return _FAILURE_TYPES.get(key, _FAILURE_TYPES["UNCLASSIFIED"])[0 if zh else 1]


def _data_summary(receipt, zh):
    rows = receipt.get("parameterRows")
    if not rows:
        return ""
    total = sum(item["total"] for item in rows.values())
    mismatch = sum(item["mismatches"] for item in rows.values())
    detail = " · ".join(f'{_COMPARISON_BRANCHES[branch][int(zh)]} {item["mismatches"]}/{item["total"]}'
                        for branch, item in rows.items())
    return (f"共 {total} 组参数，{mismatch} 组与预期不符（{detail}）" if zh else
            f"{mismatch} of {total} data rows differed from expectations ({detail})")


def _data_highlights(projection, zh):
    prior = {}
    for row, receipt in _retained_case_failures(projection):
        if receipt.get("parameterRows"):
            prior[row["id"]] = receipt
    lines = []
    for row in sorted(projection.get("obligations", []), key=_attention):
        current = _handoff_receipt(row)
        if not current or not current.get("parameterRows") or row.get("reason") == "CONFLICT":
            continue
        label = escape(_case_key(row))
        before = prior.get(row["id"])
        if before:
            lines.append(label + (" · 历史失败 · " if zh else " · Earlier failure · ") + _data_summary(before, zh))
        lines.append(label + (" · 当前 · " if zh else " · Current · ") + _data_summary(current, zh))
        if len(lines) >= 3:
            break
    return "".join(f"<p>{line}</p>" for line in lines)


def _failure_record_summary(view, projection, zh):
    """Surface retained failures without treating them as admitted findings or changing a verdict."""
    previous = [row for row in view.get("previous") or [] if isinstance(row, dict)]
    attempts = [row for row in view.get("attempts") or [] if isinstance(row, dict)]
    cases = [row for row in projection.get("obligations") or [] if isinstance(row, dict)]
    findings = [row for row in projection.get("findings") or [] if isinstance(row, dict)]
    base = [row for row in previous if row.get("decision") == "FAIL"]
    supplemental = [(row, extra) for row in previous for extra in row.get("additionalChecks") or []
                    if isinstance(extra, dict) and extra.get("decision") == "FAIL"]
    executions = [row for row in attempts if row.get("state") == "EXECUTION_FAILED"]
    case_failures = [row for row in cases if row.get("status") == "FAIL"]
    incomplete_cases = [row for row in cases if row.get("status") in ("BLOCKED", "NOT_VERIFIED")]
    comparison_failures = sum(row.get("status") == "FAIL" for row in view.get("checks") or []
                              if isinstance(row, dict))
    current_assertions = sum(state in ("FAIL", "CONFLICT") for row in cases
                             for _, _, _, state in _quality_assertions(row))
    retained = list(_retained_case_failures(projection))
    historical_assertions = sum(check.get("status") == "FAIL" for _, receipt in retained
                                for check in receipt.get("checks") or [] if isinstance(check, dict))
    unverified_previous = sum(row.get("reviewerIntegrity") == "UNVERIFIED" for row in base)
    unverified_previous += sum(row.get("reviewerIntegrity") == "UNVERIFIED" for row, _ in supplemental)
    integrity = view.get("comparisonIntegrity") or {}
    # The same-candidate historical comparison is excluded from `previous` by
    # the session owner. Its recorded decision is still a retained observation.
    unverified_current = []
    if integrity.get("status") == "UNVERIFIED":
        unverified_current = [(index, row) for index, row in enumerate(integrity.get("records") or [])
                              if isinstance(row, dict) and row.get("decision") == "FAIL"]
    unverified = unverified_previous + len(unverified_current)
    confirmed = sum(row.get("state") in ("OPEN", "RESOLVED") for row in findings)
    # A pending check belongs in the case summary. It is not a recorded failure.
    if not any((base, supplemental, executions, case_failures,
                comparison_failures, current_assertions, retained, historical_assertions, unverified)):
        return ""
    labels = (("历史基础对照失败", "Historical base comparison failures"),
              ("历史补充对照失败", "Historical supplemental comparison failures"),
              ("历史案例失败回执", "Retained case failure receipts"),
              ("当前失败案例", "Current failed cases"),
              ("当前阻断或未核实案例", "Current blocked or unverified cases"),
              ("失败断言或观测：基础对照 / 当前案例 / 历史案例",
               "Failed assertions or observations: base / current cases / historical cases"),
              ("执行错误", "Execution errors"),
              ("独立身份未核实的失败", "Failures with unverified reviewer identity"),
              ("正式确认缺陷", "Confirmed independent findings"))
    values = (len(base), len(supplemental), len(retained), len(case_failures), len(incomplete_cases),
              f"{comparison_failures} / {current_assertions} / {historical_assertions}",
              len(executions), unverified, confirmed)
    rows = facts(*((label[0 if zh else 1], str(value)) for label, value in zip(labels, values)))
    details = []
    for kind, entries in (("历史基础对照" if zh else "Base comparison", [(row, None) for row in base]),
                          ("历史补充对照" if zh else "Supplemental comparison", supplemental)):
        for row, extra in entries:
            original = row.get("report")
            href = _quality_href(Path(original).as_uri()) if isinstance(original, str) and original.startswith("/") else None
            link = (f'<a href="{escape(href)}">{"打开历史报告原件" if zh else "Open original historical report"}</a>'
                    if href else ("历史报告原件缺失" if zh else "Original historical report unavailable"))
            pin = f' · {_current_text(extra.get("pin"))}' if extra else ''
            details.append(f'<li>{kind} · {_current_text(row.get("commit"))}{pin} · {link}</li>')
    for row, receipt in retained:
        details.append(f'<li>{"历史案例失败" if zh else "Retained case failure"} · '
                       f'{_current_text(_case_key(row))} · {_current_text(receipt.get("pin"))}</li>')
    for row in executions:
        details.append(f'<li>{"执行错误" if zh else "Execution error"} · '
                       f'{_current_text(row.get("challenge"))}</li>')
    for index, row in unverified_current:
        kind = ("当前基础对照失败记录" if zh else "Current base comparison failure record") if index == 0 else (
            "当前补充对照失败记录" if zh else "Current supplemental comparison failure record")
        details.append(f'<li>{kind} · {_current_text(row.get("pin"))} · '
                       f'{"独立身份未核实" if zh else "reviewer identity unverified"}</li>')
    latest = (view.get("scopedVerdict") if view.get("status") == "INDEPENDENT_COMPARISON" and
              integrity.get("status") == "VERIFIED" else None)
    retest = ({"PASS": "最近基础对照复验通过", "FAIL": "最近基础对照复验失败"}.get(latest, "最近基础对照复验未核实")
              if zh else {"PASS": "Latest base comparison retest passed", "FAIL": "Latest base comparison retest failed"}.get(
                  latest, "Latest base comparison retest unverified"))
    if not base and not supplemental and not unverified_current:
        retest = ("本轮结果见案例清单" if zh else "See the case list for current results") if cases else ""
    prefix = retest + ("。" if zh else ". ") if retest else ""
    heading = "保留的失败历史与复验" if zh else "Retained failures and retests"
    limit = ("这些记录不自动登记缺陷，也不改变本次正式裁决。" if zh else
             "These records do not automatically register a defect or change the formal verdict.")
    trace = (f'<details><summary>{"查看失败原件索引" if zh else "Trace retained failures"}</summary>'
             f'<ul class="lines">{"".join(details)}</ul></details>') if details else ""
    return (f'<section class="failure-record"><h3>{heading}</h3>{rows}'
            f'<p>{prefix}{limit}</p>{trace}</section>')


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


def _quality_handoff(view, zh=False):
    render = text if zh else _current_text
    label = _quality_obligation_label if zh else _current_obligation_label
    join = names if zh else _current_names
    handoff = view.get("missionHandoff") or {}
    if not handoff:
        return ""
    entries = []
    for task in handoff.get("tasks", []):
        metadata = facts((("关联案例" if zh else "Related case"), render(task.get("caseId"))), (("业务义务" if zh else "Business obligation"), render(task.get("obligationId"))),
                         (("负责人" if zh else "Responsible role"), label(task.get("role"))),
                         (("执行权限" if zh else "Execution authority"), label(task.get("authority"))),
                         (("依赖" if zh else "Dependencies"), join(task.get("dependsOn"))), (("完成条件" if zh else "Completion criteria"), render(task.get("expected"))),
                         (("状态依据" if zh else "Status rationale"), label(task.get("reason"))),
                         (("恢复操作" if zh else "Recovery action"), label(task.get("recovery"))),
                         (("执行凭据摘要" if zh else "Execution receipt digests"), join(task.get("receiptPins"))))
        candidate = task.get("candidate")
        if isinstance(candidate, dict):
            metadata += _quality_target(candidate, english=not zh)
        entries.append(f'<article><h3>{render(task.get("id"))} · {_reader_state(task.get("phase"), zh)}</h3>{metadata}</article>')
    production = handoff.get("productionAdmission") or {}
    gate = ""
    if production.get("status") == "BLOCKED" and production.get("execute") is False:
        gate = ('<article><h3>Production evidence is blocked</h3><p>Continuation requires authorized single execution, authorized independent readback, '
                'and verifiable original Work and cost records. If the outcome is unknown, read back the original operation first.</p></article>')
        if zh:
            gate = ('<article><h3>生产证据受阻</h3><p>须有合法的单次执行授权、独立只读授权，以及可核实的成果与费用原件。'
                    '结果未知时先读回原操作。</p></article>')
    next_step = _current_text(_quality_next(view, view.get("context") or {}))
    if zh:
        next_step = ('按测试结果页的下一步操作，先核对下列权限和依赖。'
                     f'<details><summary>原始接续指令</summary>{next_step}</details>')
    return (f'<section><h2>{"如何继续" if zh else "Continuation"}</h2>'
            + facts((("接续状态" if zh else "Continuation state"), _reader_state(handoff.get("state"), zh)), (("下一步" if zh else "Next step"), next_step))
            + gate + "".join(entries) + '</section>')


def _quality_reviewer_history(rows, zh=False):
    entries = []
    for row in rows or []:
        identity = facts((("上任独立评审" if zh else "Previous independent reviewer"), _current_text(row.get("from"))), (("接续独立评审" if zh else "Continuing independent reviewer"), _current_text(row.get("to"))),
                         (("候选" if zh else "Candidate"), _current_text((row.get("target") or {}).get("commit"))), (("接续原因" if zh else "Reason for continuation"), _current_text(row.get("reason"))),
                         (("宿主见证摘要" if zh else "Host witness digest"), _current_text(row.get("hostCall"))), (("接续回执摘要" if zh else "Continuation receipt digest"), _current_text(row.get("pin"))))
        entries.append(f'<article>{identity}</article>')
    return f'<section><h2>{"评审接续履历" if zh else "Reviewer continuation history"}</h2>{"".join(entries)}</section>' if entries else ""


def render_obligation_artifact(view, kind):
    """Render a frozen plan or the recorded evidence for the same local Mission."""
    if kind not in ("TEST_PLAN", "EXECUTION_EVIDENCE"):
        raise ValueError("业务义务报告类型无效")
    plan = kind == "TEST_PLAN"
    zh = _reader_language(view)
    phrase = _original_phrase if zh else _current_phrase
    show_text = text if zh else _current_text
    show_value = _quality_value if zh else _current_value
    if zh:
        title = "Poochon 业务义务测试计划" if plan else "Poochon 业务义务执行证据"
    else:
        title = "Poochon Test Plan" if plan else "Poochon Execution Evidence"
    projection = view.get("businessObligations") or {}
    target = projection.get("candidate") or view.get("candidate") or {}
    snapshot = view.get("planSnapshot" if plan else "assuranceSnapshot")
    identity = facts((phrase("任务编号"), show_text(view.get("mission")))) + _quality_target(target, english=not zh)
    if snapshot:
        identity += facts((phrase("快照 SHA-256"), show_text(snapshot)))
    if not plan and view.get("verdict"):
        identity += facts((phrase("当前质量裁决"), _reader_state(view["verdict"], zh, code=True)))
    overview = _quality_scope(projection, plan=plan, english=not zh)
    sections = [f'<section class="summary"><h2>{phrase("当前候选")}</h2>{overview}{identity}</section>']
    profile = projection.get("professional") or {}
    if profile:
        req = profile["requirements"]
        lines = [(phrase("事前完整方案覆盖"), _metric(req, "designCoverage"))]
        if not plan:
            lines += [(phrase("需求验证"), _metric(req, "verificationCoverage")),
                      (phrase("需求满足"), _metric(req, "satisfaction")),
                      (phrase("核心风险验证"), _metric(profile["coreRisks"], "verificationCoverage"))]
        note = phrase("完整方案要求预先登记失败及阻塞条件。单独冻结执行判据不补计设计覆盖。")
        sections.append(f'<section><h2>{phrase("本轮登记范围")}</h2>{facts(*lines)}<p>{note}</p></section>')
    if plan:
        sections.append(_quality_original(view.get("request"), english=not zh))
        professional = projection.get("professional")
        if professional:
            for field, title_text in (("requirements", "本轮需求"), ("coreRisks", "核心风险")):
                inventory = professional[field]
                lines = [f'{i["id"]} · {i["title"]} · ' + _case_links(i) for i in inventory["items"]]
                extent = inventory.get("emptyReason") or phrase("清单已确认" if inventory["confirmedComplete"] else "范围待确认")
                sections.append(f'<section><h2>{phrase(title_text)}</h2>{_quality_list(lines)}'
                                f'<p>{show_text(extent)}</p></section>')
    else:
        sections.append(_measurement_corrections(projection, zh, evidence=True))
    for historical, rows in ((False, projection.get("obligations", [])), (True, projection.get("history", []))):
        for row in rows:
            heading = _quality_case_heading(row)
            revision = _current_case_metadata(row, zh, include_target=historical)
            if plan:
                detail = f'<p class="pending">{phrase("历史版本")}</p>' if historical else ""
                detail += _quality_obligation_plan(row, english=not zh) + _case_prose(row, zh)
                step_list = _quality_list(row.get("steps"))
                if step_list:
                    detail += f'<article><h3>{phrase("执行步骤")}</h3>{step_list}</article>'
            else:
                detail = facts((phrase("义务编号"), show_text(row.get("id"))),
                               (phrase("义务版本"), show_value(row.get("revision"))))
                detail += _quality_obligation_evidence(row, historical=historical, english=not zh)
            sections.append(f'<section><h2>{heading}</h2>{revision}{detail}</section>')
    if not projection.get("obligations") and not projection.get("history"):
        sections.append(f'<section><h2>{phrase("业务义务")}</h2><p>{phrase("暂无已冻结的业务义务。")}</p></section>')
    scope_history = _quality_scope_history(projection.get("scopeHistory"), english=not zh)
    if scope_history:
        sections.append(scope_history)
    if not plan and view.get("links"):
        sections.append(f'<section><h2>{phrase("本地原件")}</h2>{_quality_links(view["links"], None, english=not zh)}</section>')
    head = _QUALITY_DOCUMENT.replace("Poochon 当前质量报告", title)
    if not zh:
        head = head.replace('<html lang="zh-CN">', '<html lang="en">')
    return head + f'<h1>{title}</h1>{"".join(sections)}</main></body></html>'


def _conflict_release_recommendation(view, zh=False):
    required = [row for row in (view.get("businessObligations") or {}).get("obligations", [])
                if row.get("required")]
    coverage = (view.get("coverage") or {}).get("obligations", [])
    if not (any(row.get("reason") == "CONFLICT" for row in required) or
            any(row.get("status") == "CONFLICT" for row in coverage)):
        return None
    findings = (view.get("businessObligations") or {}).get("findings", [])
    confirmed_failure = any(row.get("status") == "FAIL" and row.get("reason") == "ADMITTED_FAILURE"
                            and _open_finding(row, findings) for row in required)
    if confirmed_failure:
        return ("暂缓交付，独立评审核清冲突证据，开发修复已确认的必验失败后再复验。" if zh else
                "Hold release until the independent reviewer resolves the conflicting evidence "
                "and the confirmed required failures are fixed and retested.")
    return ("暂缓交付，先由独立评审核清冲突证据。" if zh else
            "Hold release until the independent reviewer resolves the conflicting evidence.")


def _current_release_recommendation(view, scope):
    verdict = view.get("verdict")
    if verdict == "FAIL":
        return (_conflict_release_recommendation(view) or
                "Hold release. Fix the verified discrepancy and retest it against the original criteria.")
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


def _current_retest(view, zh=False):
    if not any(item.get("decision") == "FAIL" for item in view.get("previous") or []):
        return ""
    if view.get("status")=="REVIEWER_UNVERIFIED":
        return ('<section><h2>历史差异</h2><p>原失败已保留；当前对照的独立评审身份尚未核实。</p></section>' if zh else
                '<section><h2>Historical discrepancy</h2><p>The earlier failure is preserved. The current comparison lacks verified reviewer identity.</p></section>')
    comparison = view.get("scopedVerdict") if _verified_retest(view) else None
    detail = ({"PASS": "原对照失败后，本次独立对照通过。", "FAIL": "本次独立对照仍有差异。"} if zh else {
        "PASS": "The current independent comparison passed after an earlier comparison failed.",
        "FAIL": "The current independent comparison still has a discrepancy.",
    }).get(comparison, "原对照失败；当前复验结果待确认。" if zh else "An earlier comparison failed. A current retest result is pending.")
    return f'<section><h2>{"独立复验" if zh else "Independent retest"}</h2><p>{detail}</p></section>'


def _current_comparison_provenance(view, zh=False):
    execution = view.get("execution") or {}
    design = view.get("comparisonDesign") or {}
    fields = (
        (("对照输入" if zh else "Control input"), design.get("control")),
        (("变体输入" if zh else "Variant input"), design.get("variant")),
        (("执行命令" if zh else "Executed command"), execution.get("command")),
        (("开始时间" if zh else "Started at"), execution.get("startedAt")),
        (("结束时间" if zh else "Finished at"), execution.get("finishedAt")),
        (("独立确认时间" if zh else "Independent confirmation"), execution.get("verifiedAt")),
        (("主执行 SHA-256" if zh else "Primary execution SHA-256"), execution.get("rawSha256")),
        (("独立读回 SHA-256" if zh else "Independent readback SHA-256"), execution.get("readbackSha256")),
        (("独立评审" if zh else "Independent review"), execution.get("review")),
        (("证据限制" if zh else "Evidence limits"), execution.get("restrictions")),
    )
    values = [(label, text(value)) for label, value in fields if value]
    if type(execution.get("count")) is int:
        values.append((("宿主执行器报告的完成数" if zh else "Completed cases reported by the host runner"), str(execution["count"])))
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
        if _reader_language(view):
            reason = {"REMOTE_IDENTITY_UNAVAILABLE": "远程服务身份未确认",
                      "REMOTE_DESIGN_CAPABILITIES_UNVERIFIED": "所需设计能力未确认"}.get(attempt.get("reason"))
            outcome = {"NOT_STARTED": "服务确认模型调用未开始", "FAILED": "服务记录远程设计失败",
                       "UNKNOWN": "远程设计结果未知"}[attempt["outcome"]]
            cost = "无模型费用（服务回执）" if attempt["cost"] == "NOT_INCURRED" else "未知"
            pre_dispatch = []
            if reason:
                outcome, cost = "客户端未提交远程设计请求", "无模型费用（未提交请求）"
                pre_dispatch.append(("停止位置", reason))
                if attempt["target"] != candidate:
                    pre_dispatch.append(("原尝试的候选", _current_text(attempt["target"]["commit"])))
            remote_details = '<section><h2>原远程设计尝试</h2>' + facts(
                ("当前评审方式", "已请求本地独立评审" if local else "等待设计或评审交接"),
                ("原尝试状态", _reader_state(attempt["status"], True, code=True)),
                ("原远程结果", outcome), ("原模型费用", cost), *pre_dispatch,
            ) + '</section>'
        else:
            remote_details = '<section><h2>Original remote design attempt</h2>' + facts(
                ("Current review method", "Local independent review requested" if local else "Awaiting design or reviewer handoff"),
                ("Original attempt status", _current_state(attempt["status"], code=True)),
                ("Original remote outcome", outcome), ("Original model cost", cost), *pre_dispatch,
            ) + '</section>'
    request = view.get("request")
    topic = None
    if isinstance(request, str):
        user_text = _request_text(request)
        for line in user_text.splitlines():
            line = line.strip(" #*\t")
            if not line or re.search(r"(?:/Users/|/home/|file:|\bmission-[0-9a-f]{12,})", line):
                continue
            topic = re.split(r"(?<=[.!?])\s+|(?<=[。！？])", line, maxsplit=1)[0]
            break
    if topic and (len(topic) > 60 or "，" in topic):
        subject = re.sub(r"^(?:请)?(?:独立)?(?:验收|检查|复验|验证)\s*|^(?:please )?(?:independently )?(?:verify|check|retest)\s+", "", topic, flags=re.I)
        subject = re.split(r"[,，。！？]|\s+[.?!]", subject, maxsplit=1)[0].strip()
        topic = subject if len(subject) >= 4 else topic
    zh = _reader_language(view)
    # Use a reviewed business subject, without copying version headers, starter
    # commands or the entire prompt into the decision headline.
    subjects = [r.get("definition", {}).get("businessTitle") for r in
                sorted(projection.get("obligations", []), key=_attention) if r.get("required") and r.get("definition")]
    subjects = [s for s in dict.fromkeys(subjects) if s]
    if subjects:
        topic = " · ".join(subjects[:2])
        # A shared purpose works as a heading across related steps. Never promote
        # a raw request, test fixture, or one case's objective to the whole scope.
        purposes = {(r.get("definition") or {}).get("purpose") for r in
                    projection.get("obligations", []) if r.get("required")}
        if len(subjects) > 1 and len(purposes) == 1:
            purpose = next(iter(purposes))
            if purpose and len(purpose) <= (42 if zh else 90) and purpose == _handoff_safe(purpose):
                topic = purpose.rstrip("。.")
    elif topic:
        topic = re.sub(r"^(?:P?\d+(?:\.\d+)+|v\d+)[ ]*(?:更新后|升级后|after update)?[ ,，:：]*", "", topic, flags=re.I)
        if re.fullmatch(r"(?:verify (?:my work|the fix)|is this ready to ship|复验|验证修复)[.?!。！？]*", topic, re.I) or topic==request:
            topic = None
    if not topic:
        topic = next((r.get("objective") for r in projection.get("obligations", []) if r.get("objective")),
                     "本次变更的验收范围待确认" if zh else "Change under review")
    summary = _reader_summary(view, projection, context, topic, execution_status, zh)
    attachment_gaps = view.get("attachmentGaps")
    attachment_items = [
        (f"原附件 {index + 1} 缺失或已变化。" if zh else f"Original attachment {index + 1} is missing or changed.")
        if type(index) is int and index >= 0 else index
        for index in attachment_gaps
    ] if isinstance(attachment_gaps, list) else attachment_gaps
    observations = _quality_details((
        (("已报告观测" if zh else "Reported observations"), context.get("observed")),
        (("业务阻塞" if zh else "Business blockers"), context.get("businessBlockers")),
        (("产品阻塞" if zh else "Product blockers"), context.get("productBlockers")),
        (("未执行检查" if zh else "Unexecuted checks"), context.get("notExecuted")),
        (("风险" if zh else "Risks"), context.get("risks")),
    ))
    attached = _quality_list(attachment_items)
    legacy = view.get("legacyComparison") or {}
    legacy_checks = _quality_checks(view.get("checks"), english=not zh)
    comparison_provenance = _current_comparison_provenance(view, zh)
    legacy_section = ""
    if legacy or legacy_checks or comparison_provenance or view.get("scopedVerdict"):
        comparison = facts((("原始对照状态" if zh else "Original comparison status"), _reader_state(legacy.get("status") or view.get("scopedVerdict"), zh, code=True)))
        if legacy.get("reason"):
            comparison += f'<p class="lines">{(_quality_obligation_label if zh else _current_obligation_label)(legacy["reason"])}</p>'
        title = "Original independent comparison" if view.get("checks") else "Original comparison"
        integrity = view.get("comparisonIntegrity") or {}
        if zh:
            title = "原独立对照" if view.get("checks") and integrity.get("status") == "VERIFIED" else "原始对照"
        if integrity.get("status") == "UNVERIFIED":
            comparison += ('<p>评审身份未核实，保留原始观测，不计入独立验收。</p>' if zh else
                           '<p>Reviewer identity not verified. These historical observations do not count toward independent acceptance.</p>')
            for record in integrity.get("records", []):
                comparison += facts((("历史观测" if zh else "Historical observation"), _current_text(record["decision"])),
                                    (("原始记录" if zh else "Original record"), _current_text(record["pin"])))
        elif integrity.get("status") == "VERIFIED":
            comparison += facts((("冻结时的宿主见证" if zh else "Host witness at freeze"), _current_text(integrity["freeze"])),
                                (("接纳时的宿主见证" if zh else "Host witness at admission"), _current_text(integrity["admission"])))
        legacy_section = (f'<section><h2>{title}</h2>' + comparison + comparison_provenance
                          + legacy_checks + _quality_coverage(view.get("coverage"), zh) + '</section>')
    title = 'Poochon 当前质量报告' if zh else 'Poochon Quality Report'
    result_label, process_label = ('测试结果', '质量过程') if zh else ('Test Results', 'Quality Process')
    tabs = _QUALITY_TABS.format(title=title, results=result_label, process=process_label)
    results = (
        f'<h2 class="print-heading">{result_label}</h2>' + summary
        + remote_details
        + (f'<section><h2>{"附件缺口" if zh else "Attachment gaps"}</h2>{attached}</section>' if attached else "")
        + _contribution(view, projection, zh)
        + _quality_result_links(view.get("artifactLinks"), current_links, current_legacy, zh)
        + _measurement_corrections(projection, zh)
        + _current_business_cases(projection, zh)
        + _mission_case_changes(projection, zh, view)
        + _instructions(projection, zh, view)
        + _current_comparison(view, zh)
        + '<details><summary>' + ("已确认缺陷、历史失败和复验" if zh else "Findings, previous failures and retests") + '</summary>'
        + _quality_historical_failures(projection, zh)
        + _current_retest(view, zh)
        + _quality_defects_and_engineering(view, context, projection, zh) + "</details>"
        + (f'<section><h2>{"补充证据与待办" if zh else "Supplemental evidence and outstanding work"}</h2>'
           f'<p>{"这些备注不属于已接纳证据。" if zh else "These notes are outside the admitted evidence."}</p>{observations}</section>' if observations else "")
    )

    progress = view.get("status")
    if (scope and view.get("missionHandoff") and not view.get("attachmentGaps")
            and progress not in ("INPUT_CHANGED", "EVIDENCE_UNAVAILABLE")):
        # The original comparison design has its own status above.
        progress = execution_status
    audit_text = text if zh else _current_text
    identity = facts(
        (("任务编号" if zh else "Mission"), audit_text(view.get("mission"))),
        (("候选提交" if zh else "Candidate commit"), audit_text(candidate.get("commit"))),
        (("Git 文件树" if zh else "Git tree"), audit_text(candidate.get("tree"))),
        (("快照 SHA-256" if zh else "Snapshot SHA-256"), audit_text(view.get("assuranceSnapshot") or view.get("snapshot"))),
        (("原始对照的处理方式" if zh else "Original comparison disposition"), _quality_legacy_disposition(scope, english=not zh)),
        (("记录截至" if zh else "Records through"), audit_text(view.get("cutoff"))),
        (("进度" if zh else "Progress"), _reader_state(progress, zh, code=True)),
        (("开发宿主" if zh else "Coding host"), _host_name(view)),
        (("指定评审" if zh else "Assigned reviewer"), audit_text(view.get("reviewer"))),
    )
    assignment = _quality_assignment(view.get("assignment"), zh)
    supplemental = _quality_details((
        (("补充材料时间" if zh else "Supplemental material dated"), view.get("materialAsOf")),
        (("执行环境（补充材料）" if zh else "Execution environment (supplemental)"), context.get("environment")),
        (("原独立评审（历史）" if zh else "Original independent review (historical)"), context.get("originalReview")),
        (("独立读回" if zh else "Independent readback"), context.get("independentReadback")),
    ))
    if supplemental:
        supplemental = f'<section><h2>{"补充记录" if zh else "Supplemental records"}</h2><p>{"以下说明未纳入正式对照。" if zh else "These notes are outside the official comparison."}</p>{supplemental}</section>'
    obligations = []
    for historical, rows in ((False, projection.get("obligations", [])), (True, projection.get("history", []))):
        for row in rows:
            heading = escape(_current_case_title(row))
            case = _current_case_metadata(row, zh)
            if historical and row.get("target"):
                case += _quality_target(row["target"], english=not zh)
            plan = _quality_obligation_plan(row, english=not zh)
            evidence = _quality_obligation_evidence(row, historical=historical, english=not zh, include_table=False)
            steps = _quality_list(row.get("steps"))
            phase = (' · 历史版本' if zh else ' · Historical version') if historical else ''
            obligations.append(f'<details><summary>{heading}{phase}</summary>{case}<article><h3>{"业务义务与冻结计划" if zh else "Obligation and frozen plan"}</h3>'
                               f'{plan}{steps}</article><article><h3>{"执行与复核凭据" if zh else "Execution and review receipts"}</h3>{evidence}</article></details>')
    provenance = (f'<section><h2>{"业务义务与原始证据" if zh else "Business obligations and original evidence"}</h2>' + "".join(obligations) + '</section>') if obligations else ''
    work = (
        f'<h2 class="print-heading">{process_label}</h2>'
        + _professional_process(projection, zh)
        + _process_summary(view, projection, zh)
        + '<details><summary>' + ("原设计建议、执行时间与费用明细" if zh else "Design advice, execution time and cost details") + '</summary>'
        + _quality_contribution(view, context, zh) + '</details>'
        + '<details><summary>' + ("原始需求、证据与技术记录" if zh else "Original request, evidence and technical audit") + '</summary>'
        + f'<section><h2>{"任务与来源" if zh else "Mission and provenance"}</h2>{identity}</section>'
        + _quality_original(view.get("request"), english=not zh)
        + _quality_handoff(view, zh)
        + provenance
        + _quality_scope_history(projection.get("scopeHistory"), english=not zh)
        + _quality_reviewer_history(view.get("reviewerHistory"), zh)
        + (f'<section><h2>{"建议测试计划" if zh else "Proposed test plan"}</h2>{assignment}</section>' if assignment else "")
        + _quality_qi_capabilities(view, context, zh)
        + supplemental
        + _quality_historical_context(view.get("historicalContext"), links if scope else None,
                                      legacy_link if scope else None, zh)
        + legacy_section
        + _quality_history(view.get("previous"), zh=zh)
        + _quality_history(view.get("attempts"), attempts=True, zh=zh)
        + (f'<section><h2>{"本地证据与历史报告" if zh else "Local evidence and historical reports"}</h2>{_quality_links(current_links, current_legacy, english=not zh)}</section>'
           if not scope else "")
        + "</details>"
    )
    head = _QUALITY_DOCUMENT
    if not zh:
        head = head.replace('<html lang="zh-CN">', '<html lang="en">').replace('Poochon 当前质量报告', title)
    script = ""
    if 'class="copy-task"' in results:
        pin = b64encode(sha256(_COPY_TASK.encode()).digest()).decode("ascii")
        head = head.replace("default-src 'none';", f"default-src 'none'; script-src 'sha256-{pin}';", 1)
        script = f"<script>{_COPY_TASK}</script>"
    stamp = ('<footer class="print-heading">' + _current_text(view.get("mission")) + ' · '
             + _current_text(candidate.get("commit")) + ('<br>记录截至 ' if zh else '<br>Records through ') + _current_text(view.get("cutoff")) + '</footer>')
    return head + tabs + f'<div id="outcome">{results}</div><div id="work">{work}</div>{stamp}</main>{script}</body></html>'


# No document data is executable. Only this constant is permitted by the report CSP.
_COPY_TASK = """for (const button of document.querySelectorAll('button.copy-task')) {
  button.addEventListener('click', async () => {
    const task = document.getElementById(button.dataset.copyTarget);
    const feedback = button.nextElementSibling;
    const zh = document.documentElement.lang.startsWith('zh');
    const value = task.innerText.replace(/^Mission [^ ]+ /, () => 'Mission ' + button.dataset.mission + ' ');
    try {
      await navigator.clipboard.writeText(value);
      feedback.textContent = zh ? '已复制，含完整任务编号。' : 'Copied with the complete task ID.';
    } catch {
      task.textContent = value;
      const selection = window.getSelection();
      selection.selectAllChildren(task);
      feedback.textContent = zh ? '请按 ⌘C 或 Ctrl+C 复制已选文字。' : 'Press ⌘C or Ctrl+C to copy the selected text.';
    }
  });
}"""


_QUALITY_DOCUMENT = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>Poochon 当前质量报告</title>
<style>
:root{color-scheme:light}
.completion,.rates{display:grid;gap:.65rem;padding:.6rem 0}.completion{grid-template-columns:1fr 2fr;align-items:center}
.completion b,.rates b,.case small{display:block}.completion>div:first-child b{font-size:1.2rem}
.distribution{display:flex;flex-wrap:wrap;gap:.25rem .8rem}.distribution span{white-space:nowrap}.distribution span b{display:inline}
.rates{grid-template-columns:repeat(4,minmax(0,1fr));border-block:1px solid #d5dfe8}.rates span,.completion span{font-size:.84rem;color:#46596a}
.compact summary{font-size:.89rem;color:#365674}.next p+h3{margin-top:.6rem}
@media screen{@supports selector(:has(*)){.cases>.empty{display:block}}}.empty{display:none}.task{padding:.8rem;background:#f0f6fa;border-left:3px solid #225899;user-select:all}
.case small{font-weight:450;margin-left:1.2rem}.filters{display:flex;flex-wrap:wrap;gap:.4rem}
.filters label{gap:.35rem;padding:.35rem 0;border:0;font-size:.85rem}.filters select{padding:.45rem;border-radius:.38rem;border:1px solid #abbdcd;background:white;color:inherit}
@media(max-width:42rem){.rates{grid-template-columns:repeat(2,1fr)}.completion{grid-template-columns:1fr}}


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
.action-handoff .task{font-size:.92rem;line-height:1.5;max-height:14rem;overflow:auto;white-space:pre-wrap;padding:.65rem;background:#f4f7fb}
.copy-task{padding:.6rem .85rem;color:#fff;background:#194a86;border:0;border-radius:.45rem;font:inherit;cursor:pointer}
.copy-feedback{margin-inline-start:.5rem;font-size:.88rem;color:#31557d}
.summary .next h3:not(:first-child){margin-top:.48rem}
@media(max-width:32rem){.summary{font-size:.9rem;line-height:1.4}.summary .next{margin-top:.45rem}.verdict{margin:.1rem 0}}
@media print{body{background:#fff;font-size:10pt;line-height:1.3}main{width:auto;padding:0}label{display:none}.print-heading{display:block;margin-top:.6rem}
#outcome details:not(.case),#work details,.action-handoff,.filters,.empty,.cases .case>:not(summary),section:has(.action-handoff){display:none!important}
#outcome .case::details-content{display:none!important}
#outcome .case{break-inside:avoid;padding:3pt;margin:2pt 0}
#outcome section,#work section{padding:5pt;margin-top:5pt}
footer{font:9pt monospace}

details::details-content{content-visibility:visible}thead{display:table-header-group}tr,h2,h3{break-inside:avoid}
h2,h3{break-after:avoid}}
</style></head><body><main>
"""

_QUALITY_TABS = """<h1>{title}</h1>
<input type="radio" name="view" id="results" checked><label for="results">{results}</label>
<input type="radio" name="view" id="process"><label for="process">{process}</label>"""


def _mission_case_changes(projection, zh, view):
    scope = projection.get('scope')
    if not scope:
        return ''
    bound = scope.get('candidateBound') is True
    changes = (projection.get('scopeCaseChanges') or {}) if bound else {}
    statuses = {
        'FIRST_IN_MISSION': ("首次纳入本次验收", "First in this Mission"),
        'RETAINED': ("案例定义沿用", "Definition retained"),
        'UNKNOWN': ("变动待确认", "Change unknown"),
    }
    counts = dict.fromkeys(statuses, 0)
    labels = []
    history = {}
    for row in projection.get('history', []):
        history.setdefault(row['id'], []).extend(row.get('receipts', []))
    for number, case in enumerate(sorted(projection['obligations'], key=_attention)):
        identity = case['case']['id']
        status = changes.get(identity, 'UNKNOWN')
        if status not in statuses:
            status = 'UNKNOWN'
        counts[status] += 1
        metadata = [statuses[status][0 if zh else 1]]
        version = (case.get('definition') or {}).get('version')
        metadata.append((f"案例定义 v{version}" if zh else f"Case definition v{version}") if version else
                        ("案例定义版本未知" if zh else "Case definition version unknown"))
        revision = case.get('revision')
        if revision:
            metadata.append(f"义务修订 {revision}" if zh else f"Obligation revision {revision}")
        metadata.append(("计划已冻结" if zh else "Plan frozen") if case.get('planFreeze') else
                        ("待复核" if zh else "Review required"))
        metadata.extend(_mission_case_evidence(case, history.get(case['id'], []), bound, zh))
        labels.append(f'<li><a href="#report-case-{number}">{text(identity)} · '
                      f'{text(_case_name(case))}</a> · {text(" · ".join(metadata))}</li>')
    summary = ' · '.join(f'{statuses[key][0 if zh else 1]} {count}' for key, count in counts.items() if count)
    if not bound:
        basis = "当前候选的验收范围待确认。" if zh else "Scope for the current candidate is unconfirmed."
    elif scope.get('revision') == 1:
        basis = "这是本次验收首个已登记范围。" if zh else "This is the first registered scope for this Mission."
    else:
        basis = "对照本次验收上一版已登记范围。" if zh else "Compared with the previous registered scope for this Mission."
    heading = "本次验收案例变动" if zh else "Mission case changes"
    details = "查看本次验收案例" if zh else "View Mission cases"
    library = "查看项目案例库" if zh else "View project test library"
    command = "/poochon:poochon" if _host_name(view) == "Claude Code" else "$poochon"
    note = (f"本报告没有项目案例库的统计。向宿主提出“{command} 显示我的测试案例库”，核对获准的定义、更新、退役和待复核项。"
            "如已获准检查本地测试，请让宿主列出本版需要复验的案例和排除原因。必要回归仍需独立评审确认。"
            if zh else f"Project library totals are unknown here. Ask your host “{command} Show my test library.” "
            "Review approved definitions, updates, retirements and cases needing review. If local test inspection "
            "is authorized, ask which cases need retesting and why others were excluded. "
            "An independent reviewer decides which regressions are required.")
    return (f'<section><h2>{heading}</h2><p>{basis}</p><p>{summary}</p>'
            f'<details><summary>{details}</summary><ul>{"".join(labels)}</ul></details>'
            f'<details><summary>{library}</summary><p>{note}</p></details></section>')


def _mission_case_evidence(case, older, bound, zh):
    scope_status = case.get('scopeStatus') if bound else None
    scope_labels = {
        'REQUIRED': ('选入必验范围', 'Required in current scope'),
        'OPTIONAL': ('选入可选范围', 'Optional in current scope'),
        'DEFERRED': ('本轮延后', 'Deferred in current scope'),
        'NOT_APPLICABLE': ('本轮不适用', 'Inapplicable in current scope'),
    }
    lang = 0 if zh else 1
    yield scope_labels.get(scope_status, ('本轮选案待确认', 'Current scope selection unconfirmed'))[lang]
    receipts = case.get('receipts', [])
    current = _current_case_receipts(case) if bound else set()
    yield (('有本轮执行回执', 'Current execution receipt recorded') if current else
           ('本轮执行待确认', 'Current execution unconfirmed'))[lang]
    if any(row.get('checks') and row.get('pin') not in current for row in [*older, *receipts]):
        yield '早期回执已读回' if zh else 'Earlier evidence read back'
    if bound and _quality_admitted(case):
        yield '本轮证据已接纳' if zh else 'Current evidence admitted'


def library_terms(case):
    """Only human-readable definition text is searchable, never raw JSON or private bindings."""
    terms = [case['id'], case['lifecycle'].replace('_', ' ')]
    for row in case['versions']:
        terms.extend([f"v{row['version']}", row['priority'], row['primaryTestType'], row['businessTitle'],
                      row['objective'], row['purpose'], row['risk'], row['environment'], row['method'], row['expected']])
        for key in ('requirements', 'risks', 'prerequisites', 'steps', 'failWhen', 'blockWhen', 'evidenceRequirements'):
            terms.extend(row[key])
        if retirement := row.get('retirement'):
            terms.extend((retirement['reason'], retirement['basis'].replace('_', ' ')))
        for source in row['sources']:
            terms.append(source['executableRef'] or '')
            for finding in source['historicalFindings']:
                terms.extend((finding['title'], finding['cause']))
    return '\n'.join(terms).lower()


_LIBRARY_FILTER = """const cases = [...document.querySelectorAll('[data-case]')];
const field = id => document.getElementById(id);
let selected = null;
function filter() {
  const query = field('search').value.toLowerCase().trim();
  let matches = 0;
  for (const card of cases) {
    card.hidden = (selected !== null && !selected.has(card.dataset.row)) ||
      !card.dataset.terms.includes(query) ||
      ['priority', 'type', 'state'].some(id => field(id).value && field(id).value !== card.dataset[id]);
    if (!card.hidden) matches++;
  }
  field('count').textContent = matches + ' of ' + cases.length + ' shown';
}
function restoreView() {
  const [stamp, indices] = location.hash.slice(1).split('.');
  selected = indices !== undefined && stamp === field('count').dataset.revision ?
    new Set(indices.split(',')) : null;
  field('reset').hidden = !location.hash;
  field('notice').textContent = location.hash && !selected ?
    'The library changed. Showing the current cases. Search again to narrow them.' : '';
  filter();
}
document.querySelector('.filters').addEventListener('input', filter);
field('reset').addEventListener('click', () => {
  ['priority','type','state','search'].forEach(id => field(id).value = '');
  location.hash = '';
  restoreView();
});
window.addEventListener('hashchange', restoreView);
restoreView();"""


def _library_overview(cases):
    """Only approved definitions belong in the shared, project-wide document."""
    changes = []
    prior_findings = set()
    referenced = 0
    for case in cases:
        for version in case['versions']:
            label = f'{case["id"]} v{version["version"]}'
            if retirement := version.get('retirement'):
                changes.append((retirement['approvedAt'], label, 'Retired'))
            if version['version'] == case.get('selectedVersion') and any(
                    source['executableRef'] for source in version['sources']):
                referenced += 1
            for source in version['sources']:
                changes.append((source['approvedAt'], label, 'Approved for reuse'))
                if source['historicalFindings']:
                    prior_findings.add(case['id'])
    latest = [f'{when[:10]} · {label} · {action}' for when, label, action in sorted(changes, reverse=True)[:4]]
    return ('<h3>Recent changes to approved cases</h3>' + _quality_list(latest)
            + f'<p>Eligible cases with a test reference · {referenced}. '
            + f'Cases with findings from earlier reviews · {len(prior_findings)}.</p>'
            + '<details><summary>What needs a regression check?</summary>'
            + '<p>Ask Poochon to compare this checkout with the approved cases. Review affected cases, '
            + 'blocked prerequisites and exclusions before running tests. A reference does not prove execution.</p>'
            + '<p>Open the original quality report in its authorized session for past results and evidence. '
            + 'This library cannot certify the current version.</p></details>')


def render_library(result):
    """A private, local view with fixed, CSP-pinned controls. All case text is inert."""
    script = b64encode(sha256(_LIBRARY_FILTER.encode()).digest()).decode('ascii')
    head = _QUALITY_DOCUMENT.replace('<html lang="zh-CN">', '<html lang="en">').replace(
        'Poochon 当前质量报告', 'Poochon project test library').replace(
        "default-src 'none';", f"default-src 'none'; script-src 'sha256-{script}';", 1)
    rows = result['cases']
    labels = {'priority': 'Priority', 'type': 'Type', 'state': 'Activity'}
    values = {key: set() for key in labels}
    cards = []
    for case in rows:
        current = case['versions'][-1]
        priority, kind, state = current['priority'], current['primaryTestType'], case['lifecycle']
        if state == 'NEEDS_REVIEW':
            priority = 'Review' if len({v['priority'] for v in case['versions']}) > 1 else priority
            kind = 'Review' if len({v['primaryTestType'] for v in case['versions']}) > 1 else kind
        for key, value in zip(labels, (priority, kind, state)):
            values[key].add(value)
        versions = []
        for row in reversed(case['versions']):
            sources = []
            for entry in row['sources']:
                findings = [f'{item["title"]} · {item["cause"]} · {item["recurrenceCount"]} recorded recurrences'
                            for item in entry['historicalFindings']]
                asset = text(entry['executableRef']) if entry['executableRef'] else "No portable reference"
                sources.append('<article><h3>Original scope and assets</h3>' + facts(
                    ('Scope', text(entry['scopeStatus'])), ('Registered', text(entry['registeredAt'])),
                    ('Approved for reuse', text(entry['approvedAt'])), ('Candidate', text(entry['candidate'][:12])),
                    ('Test reference', asset), ('Source', text(entry['source'][:16])),
                    ('Scope pin', text(entry['scopePin'][:16]))) +
                    ('<h3>Recorded defect history</h3>' + _quality_list(findings) if findings else '') + '</article>')
            description = facts(
                ('Objective', text(row['objective'])), ('Purpose', text(row['purpose'])), ('Risk', text(row['risk'])),
                ('Requirements', _quality_list(row['requirements']) or 'Unknown'),
                ('Core risks', _quality_list(row['risks']) or 'Unknown'),
                ('Environment', text(row['environment'])), ('Method', text(row['method'])),
                ('Prerequisites', _quality_list(row['prerequisites']) or 'None listed'),
                ('Steps', _quality_list(row['steps'])), ('Expected', text(row['expected'])),
                ('Fail when', _quality_list(row['failWhen'])), ('Blocked when', _quality_list(row['blockWhen'])),
                ('Evidence needed', _quality_list(row['evidenceRequirements'])))
            if retirement := row.get('retirement'):
                description = ('<h3>Retired from project reuse</h3>' + facts(
                    ('Basis', text(retirement['basis'].replace('_', ' ').title())),
                    ('Reason', text(retirement['reason'])), ('Approved', text(retirement['approvedAt']))) + description)
            versions.append(f'<details><summary>v{row["version"]} · {text(row["businessTitle"])} · '
                            f'{text(row["priority"])} · {text(row["primaryTestType"])}'
                            + (' · Retired' if 'retirement' in row else '') + '</summary>'
                            + description + ''.join(sources) + '</details>')
        title = ('Conflicting or incomplete versions. Review all entries.' if state == 'NEEDS_REVIEW'
                 else current['businessTitle'])
        cards.append(f'<details data-case data-row="{len(cards)}" data-terms="{escape(library_terms(case))}" '
                     f'data-priority="{escape(priority)}" data-type="{escape(kind)}" '
                     f'data-state="{escape(state)}"><summary>{text(case["id"])} · {text(title)}'
                     f'<small>{text(priority)} · {text(kind)} · {text(state.replace("_", " ").title())}'
                     f' · {len(versions)} {"definition" if len(versions) == 1 else "definitions"}</small></summary>{"".join(versions)}</details>')
    selectors = []
    for key, label in labels.items():
        options = ''.join(f'<option value="{escape(v)}">{text(v.replace("_", " ").title() if key == "state" else v)}</option>'
                          for v in sorted(values[key]))
        selectors.append(f'<label>{label}<select id="{key}"><option value="">All</option>{options}</select></label>')
    counts = result['caseCounts']
    return (head + '<style>input#search{position:static;clip-path:none;width:14rem;max-width:60vw;height:2.5rem;'
            'border:1px solid #abbdcd;border-radius:.4rem;padding:.5rem;font:inherit}input#search:focus-visible{outline:2px solid #225899}'
            '[data-case]>summary small{display:block;padding-left:1rem;font-weight:450}'
            'details details{padding-inline:.75rem;background:#f5f8fb}article{padding-bottom:1rem}</style>'
            '<h1>Project test library</h1><section class="summary"><h2>' + text(result['collection']) + '</h2>'
            f'<p>{counts["eligible"]} eligible ({counts["updated"]} updated) · {counts["retired"]} retired '
            f'· {counts["needsReview"]} need definition review</p>'
            f'<p>Retired definitions retained · {counts["retiredDefinitions"]} &nbsp; '
            f'Approved sources · {result["approvedSources"]}</p>'
            + _library_overview(rows) +
            '<p>Past findings describe earlier candidates. No permission carries over.</p>'
            '<small>Only approved summaries are visible. Exported copies remain available after revocation.</small></section>'
            '<section><div class="filters"><label>Search<input type="search" id="search"></label>' + ''.join(selectors)
            + '<button id="reset" type="button" hidden>Show all cases</button></div><p id="notice"></p>'
            + f'<p id="count" data-revision="{result["viewRevision"]}" role="status"></p>' + ''.join(cards)
            + '</section></main><script>' + _LIBRARY_FILTER + '</script></body></html>')
