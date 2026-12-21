"""A local, static reading of a reviewed plan and its saved results. No execution."""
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
