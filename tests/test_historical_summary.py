"""Synthetic report fixtures for retained failures in the reader summary."""
import copy
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "poochon"))
from display import render_current_quality


class HistoricalSummaryTest(unittest.TestCase):
    def view(self, request="Check the handoff."):
        return dict(request=request, mission="synthetic", status="INDEPENDENT_COMPARISON",
                    verdict="PARTIAL", scopedVerdict="PASS", acceptance="OPEN",
                    comparisonIntegrity=dict(status="VERIFIED", freeze="f" * 64, admission="e" * 64),
                    candidate=dict(commit="a" * 40, tree="b" * 40),
                    businessObligations=dict(verdict="PARTIAL", obligations=[], history=[], findings=[]))

    def result(self, view):
        return render_current_quality(view).split('<div id="work">', 1)[0]

    def test_decision_explains_accepted_requirements_and_actual_review_boundary(self):
        from display import _reason_and_next, _contribution
        row = dict(id="verify", case={"id":"data"}, status="PASS", required=True,
                   environment="ISOLATED", method="SINGLE_EXECUTION",
                   definition=dict(businessTitle="Review saved preferences", priority="P0",
                                   method=dict(name="SINGLE_EXECUTION", reason="Keep one original action.")),
                   receipts=[dict(pin="r", evidenceState="ADMITTED", decision="PASS")], admittedPins=["r"])
        item = dict(status="PASS", title="Alerts stay disabled after reloading <inbox>.", caseIds=["data"])
        projection = dict(obligations=[row], professional=dict(requirements=dict(
            confirmedComplete=True, items=[item, dict(item, title="Unlinked claim",caseIds=["other"])])))
        view = self.view()
        view["verdict"] = "PASS"
        original = copy.deepcopy(projection)
        reason, _ = _reason_and_next(view, projection, {}, False)
        self.assertIn("Alerts stay disabled after reloading &lt;inbox&gt;", reason)
        self.assertIn("isolated", reason)
        self.assertNotIn("Unlinked claim", reason)
        self.assertNotIn("Review saved preferences", reason)
        self.assertNotIn("Independent rerun", reason)
        self.assertEqual(original, projection)
        item["title"] = "重新打开后提醒保持关闭"
        reason, _ = _reason_and_next(view, projection, {}, True)
        self.assertIn(item["title"], reason)
        self.assertIn("隔离环境", reason)
        self.assertIn("独立读回", reason)
        contribution = _contribution(view, projection, True)
        self.assertNotIn("Single Execution", contribution)
        self.assertNotIn("data ·", contribution)
        self.assertIn("Keep one original action.", contribution)
        projection["obligations"].append(dict(id="later", required=False, status="DEFERRED",objective="Live delivery"))
        self.assertIn("Live delivery", _reason_and_next(view, projection, {}, False)[0])
        row["admittedPins"] = []
        self.assertNotIn(item["title"], _reason_and_next(view, projection, {}, True)[0])
        self.assertNotIn("独立读回确认", _contribution(view, projection, True))
        row.update(status="BLOCKED", reason="EVIDENCE_EXPIRED")
        self.assertIn("历史复验", _reason_and_next(view, projection, {}, True)[0])

    def test_decision_never_promotes_inactive_or_optional_limits(self):
        from display import _decision_limits
        old = dict(pin="old", evidenceState="ADMITTED", restrictions="Earlier run")
        current = dict(pin="active", evidenceState="ADMITTED",
                       restrictions="Fixtures only. No manual <review> or external run.")
        row = dict(id="archive", objective="Historical view", status="PASS", required=True,
                   admittedPins=["active"], receipts=[old, current])
        other = dict(row, required=False, receipts=[dict(current, restrictions="Optional.")])
        projection = dict(obligations=[row, other])
        note = _decision_limits(projection, False)
        self.assertIn("Verification limits · Fixtures only.", note)
        self.assertIn("No manual &lt;review&gt; or external run.", note)
        self.assertNotIn("Earlier run", note)
        self.assertNotIn("Optional", note)
        current["restrictions"] = "本轮只使用离线样本。正文能读，但图片仍须另行核验。其他设备未覆盖。"
        lead = _decision_limits(projection, True).split("</summary>")[0]
        self.assertIn("正文能读，但图片仍须另行核验。", lead)
        self.assertNotIn("其他设备", lead)
        self.assertIn("其他设备未覆盖。", _decision_limits(projection, True))
        current["restrictions"] = "One device. Works in portrait but not in landscape. No other sizes."
        self.assertIn("not in landscape.", _decision_limits(projection, False).split("</summary>")[0])
        current["restrictions"] = "使用模拟输入。确认界面响应，但没有验证后台任务，例如 queue_entry 是否已保存。"
        short, expanded = _decision_limits(projection, True).split("</summary>")
        self.assertIn("没有验证后台任务", short)
        self.assertNotIn("queue_entry", short)
        self.assertIn(current["restrictions"], expanded)
        row["status"] = "BLOCKED"
        self.assertFalse(_decision_limits(projection, True))

    def test_previous_failure_survives_pass_and_links_original_without_registering_defect(self):
        view = self.view()
        view["previous"] = [dict(commit="c" * 40, decision="FAIL",
                                 report="/tmp/synthetic-previous.html",
                                 additionalChecks=[dict(decision="FAIL", pin="d" * 64)])]
        original = copy.deepcopy(view)
        result = self.result(view)
        self.assertIn("Historical base comparison failures</dt><dd>1", result)
        self.assertIn("Historical supplemental comparison failures</dt><dd>1", result)
        self.assertIn("Confirmed independent findings</dt><dd>0", result)
        self.assertIn("Latest base comparison retest passed", result)
        self.assertIn('href="file:///tmp/synthetic-previous.html"', result)
        self.assertIn("Partially verified", result)
        self.assertEqual(view, original)

    def test_missing_original_and_unverified_identity_are_explicit(self):
        view = self.view("核验交付流程。")
        view.update(scopedVerdict="NOT_VERIFIED", previous=[dict(
            commit="c" * 40, decision="FAIL", reviewerIntegrity="UNVERIFIED")])
        result = self.result(view)
        self.assertIn("历史基础对照失败</dt><dd>1", result)
        self.assertIn("独立身份未核实的失败</dt><dd>1", result)
        self.assertIn("最近基础对照复验未核实", result)
        self.assertIn("历史报告原件缺失", result)
        self.assertIn("正式确认缺陷</dt><dd>0", result)

    def test_case_assertion_and_execution_failures_are_separate_from_findings(self):
        view = self.view()
        failed = dict(pin="e" * 64, decision="FAIL", evidenceState="ADMITTED", checks=[
            dict(name="notice", expected=1, actual=0, status="FAIL")])
        passed = dict(pin="f" * 64, decision="PASS", checks=[
            dict(name="notice", expected=1, actual=1, status="PASS")])
        row = dict(id="case_1", case=dict(id="C-01"), objective="Send a notice.",
                   status="FAIL", challenge="d" * 64, oracle=dict(values=dict(notice=1)),
                   admittedPins=[failed["pin"]], receipts=[failed, passed])
        view["businessObligations"]["obligations"] = [row]
        view["businessObligations"]["history"] = [dict(row, admittedPins=[], receipts=[failed])]
        view["attempts"] = [dict(state="EXECUTION_FAILED", challenge="b" * 64)]
        result = self.result(view)
        self.assertIn("Current failed cases</dt><dd>1", result)
        self.assertIn("Failed assertions or observations: base / current cases / historical cases</dt><dd>0 / 1 / 0", result)
        self.assertIn("Execution errors</dt><dd>1", result)
        self.assertIn("Confirmed independent findings</dt><dd>0", result)
        self.assertIn("Trace retained failures", result)

    def test_base_failed_observation_with_unverified_identity_is_not_a_confirmed_retest(self):
        view = self.view()
        view.update(status="REVIEWER_UNVERIFIED", scopedVerdict="FAIL",
                    comparisonIntegrity=dict(status="UNVERIFIED"),
                    checks=[dict(name="control", status="FAIL")],
                    previous=[dict(commit="c" * 40, decision="FAIL")])
        result = self.result(view)
        self.assertIn("Failed assertions or observations: base / current cases / historical cases</dt><dd>1 / 0 / 0", result)
        self.assertIn("Latest base comparison retest unverified", result)
        self.assertNotIn("Latest base comparison retest failed", result)

    def test_no_failure_adds_no_summary(self):
        result = self.result(self.view())
        self.assertNotIn("Retained failures and retests", result)
        self.assertNotIn("Historical base comparison failures", result)

    def test_incomplete_work_alone_is_not_a_failure_history(self):
        for status in ("BLOCKED", "NOT_VERIFIED"):
            with self.subTest(status=status):
                view = self.view()
                view["businessObligations"]["obligations"] = [dict(id="pending", status=status)]
                result = self.result(view)
                self.assertNotIn('class="failure-record"', result)
                self.assertNotIn("See current case outcomes above", result)
                self.assertIn("pending", result)

    def test_current_and_historical_failure_still_visible_after_release_advice(self):
        view = self.view()
        view["previous"] = [dict(commit="f" * 40, decision="FAIL")]
        view["businessObligations"]["obligations"] = [dict(id="current", status="FAIL")]
        result = self.result(view)
        self.assertIn("Historical base comparison failures</dt><dd>1", result)
        self.assertIn("Current failed cases</dt><dd>1", result)
        self.assertLess(result.index('class="next"'), result.index('class="failure-record"'))

    def test_failure_summary_only_points_to_cases_when_they_exist(self):
        for request, link, limit in (("Check the handoff.", "See the case list", "do not automatically register"),
                                     ("核验交付结果。", "见案例清单", "不自动登记缺陷")):
            for kind in ("comparison", "execution"):
                with self.subTest(request=request, kind=kind):
                    view = self.view(request)
                    if kind == "execution":
                        view.update(status="EXECUTION_FAILED", scopedVerdict="NOT_VERIFIED",
                                    attempts=[dict(state="EXECUTION_FAILED", challenge="c" * 64)])
                    else:
                        view.update(scopedVerdict="FAIL", checks=[dict(name="control", status="FAIL")])
                    result = self.result(view)
                    self.assertIn(limit, result)
                    self.assertNotIn(link, result)
                    view["businessObligations"]["obligations"] = [dict(id="active", status="FAIL")]
                    self.assertIn(link, self.result(view))

    def test_reader_language_survives_technical_identifiers_and_a_different_design_language(self):
        for request, objective, language in (
                ("[$poochon](file:///private/local/skills/poochon/SKILL.md) 验收修复", "Check saved work", "zh-CN"),
                ("/poochon:poochon Check saved work.", "确认刷新后仍可查看原文", "en"),
                ("请复验 mission-0123456789abcdef01234567。", "Archive", "zh-CN"),
                ("复验 " + "a" * 40, "Check the release", "zh-CN"),
                ("https://example.test/issue/134 请复验", "Check the fix", "zh-CN"),
                ("mission-0123456789abcdef01234567", "核实数据保存", "zh-CN"),
                ("", "确认刷新后仍可查看原文", "zh-CN")):
            with self.subTest(request=request):
                view = self.view(request)
                view["businessObligations"]["obligations"] = [
                    dict(id="C-01", objective=objective, status="BLOCKED")]
                rendered = render_current_quality(view)
                self.assertIn(f'<html lang="{language}">', rendered)
                labels = (('测试结果', '质量过程') if language == 'zh-CN'
                          else ('Test Results', 'Quality Process'))
                for key, label in zip(('results','process'), labels):
                    self.assertIn(f'for="{key}">{label}</label>', rendered)
                    self.assertIn(f'<h2 class="print-heading">{label}</h2>', rendered)
                title = 'Poochon 当前质量报告' if language == 'zh-CN' else 'Poochon Quality Report'
                self.assertIn(f'<h1>{title}</h1>', rendered)
                self.assertIn(f'<title>{title}</title>', rendered)

    def test_chinese_results_expansion_localizes_product_chrome_only(self):
        view = self.view("请核验保存后的订单状态。")
        view.update(execution=dict(status="COMPLETED"), executionStatus="COMPLETED",
                    checks=[dict(name="control · saved_state", expected="原值", actual="原值", status="PASS")])
        row = dict(id="case_1", case=dict(id="C-01", title="订单状态读回"),
                   objective="读取原始 <order> 记录。", required=True, scopeStatus="REQUIRED",
                   status="PASS", reason="ADMITTED_EVIDENCE", environment="ISOLATED",
                   challenge="c" * 64, oracle=dict(control=dict(saved_state="原值")),
                   admittedPins=["p"], receipts=[dict(pin="p", evidenceState="ADMITTED",
                       decision="PASS", review="Raw English source note", checks=[dict(
                           name="对照 · saved_state", expected="原值", actual="原值", status="PASS")])])
        view["businessObligations"].update(declaredRequired=["case_1"], obligations=[row],
                                          findings=[dict(id="defect_1", title="旧状态", state="OPEN")])
        results = self.result(view)
        for label in ("执行已结束", "待业务验收", "本轮必验", "独立证据已正式接纳",
                      "验收范围", "缺陷与复验", "对照案例", "测试计划", "执行证据"):
            self.assertIn(label, results)
        for label in ("Execution complete", "Awaiting business acceptance",
                      "Required · Pass · Independent evidence admitted", "Acceptance scope",
                      "Defects and retest", "Control case", "Test plan", "Execution evidence"):
            self.assertNotIn(label, results)
        self.assertIn("Raw English source note", results)
        self.assertIn("saved_state", results)
        self.assertIn("&lt;order&gt;", results)
        empty = self.result(self.view("请核验保存后的订单状态。"))
        self.assertIn("验收范围</h2><p>完整验收范围待确认", empty)
        self.assertNotIn("Full acceptance scope is unconfirmed", empty)
        pending = copy.deepcopy(view)
        pending_row = pending["businessObligations"]["obligations"][0]
        pending_row.pop("challenge")
        pending_row["planFreeze"] = dict(pin="f" * 64)
        self.assertIn("测试计划已冻结，等待执行挑战", self.result(pending))

    def test_chinese_filter_and_legacy_case_preserve_version_environment_and_results(self):
        view = self.view("请复验已有的导出功能，区分通过和失败。")
        row = dict(id="export", revision=3, case=dict(type="E2E", title="导出文件"),
                   objective="导出已选记录", required=True, status="FAIL", reason="ADMITTED_FAILURE",
                   environment="ISOLATED", receipts=[])
        other = dict(row, id="imported", status="PASS", reason="ADMITTED_EVIDENCE")
        view["businessObligations"].update(obligations=[row, other])
        html = self.result(view)
        for word in ("计划第 3 版", "端到端", "隔离环境", ">失败</option>", ">通过</option>", "通过 1", "失败 1"):
            self.assertIn(word, html)
        self.assertNotIn("Unknown · 2", html)

    def test_chinese_process_preserves_receipt_timeline_and_foreign_source_text(self):
        view = self.view("请验证历史记录能否从本机恢复。")
        stamp = "2026-01-10T10:00:00.041234Z"
        interval = dict(startedAt=stamp, finishedAt="2026-01-10T10:00:00.090123Z")
        row = dict(id="restore", objective="History and original records", revision=1, status="PASS",
                   reason="ADMITTED_EVIDENCE", admittedPins=["p"], required=True, receipts=[
                       dict(pin="p", evidenceState="ADMITTED", decision="PASS", review="Review <raw>",
                            executionTimeline=dict(primary=interval))])
        view["businessObligations"].update(obligations=[row])
        view.update(processTiming=[dict(label="Total native host execution", value=0.049, unit="seconds")],
                    processFacts=[dict(id="QI07", role="REVIEWER", state="RECORDED", detail="Raw note <v2>")],
                    missionHandoff=dict(state="COMPLETED", tasks=[]))
        before = copy.deepcopy(view)
        work = render_current_quality(view).split('<div id="work">', 1)[1]
        for label in ("任务与来源", "宿主执行", "执行与复核凭据", "执行已结束", "质量贡献", "0.049 秒",
                      stamp, interval["finishedAt"], "History and original records", "Review &lt;raw&gt;", "Raw note &lt;v2&gt;"):
            self.assertIn(label, work)
        self.assertEqual(view, before)

    def test_unverified_current_record_is_visible_without_a_current_fail_verdict(self):
        view = self.view()
        view.update(status="REVIEWER_UNVERIFIED", scopedVerdict="NOT_VERIFIED",
                    comparisonIntegrity=dict(status="UNVERIFIED", recordedFailure=True, records=[
                        dict(pin="a" * 64, decision="PASS"),
                        dict(pin="b" * 64, decision="FAIL")]))
        result = self.result(view)
        self.assertIn("Failures with unverified reviewer identity</dt><dd>1", result)
        self.assertIn("Current supplemental comparison failure record", result)
        self.assertIn("b" * 64, result)
        self.assertIn("Latest base comparison retest unverified", result)
        self.assertNotIn("Latest base comparison retest passed", result)
        self.assertIn("Confirmed independent findings</dt><dd>0", result)

    def test_unverified_previous_base_and_supplement_are_counted_without_double_counting_current(self):
        view = self.view()
        view.update(status="REVIEWER_UNVERIFIED", scopedVerdict="NOT_VERIFIED",
                    comparisonIntegrity=dict(status="UNVERIFIED", records=[dict(
                        pin="a" * 64, decision="FAIL")]), previous=[dict(
                        commit="c" * 40, decision="FAIL", reviewerIntegrity="UNVERIFIED",
                        additionalChecks=[dict(pin="d" * 64, decision="FAIL")])])
        result = self.result(view)
        self.assertIn("Historical base comparison failures</dt><dd>1", result)
        self.assertIn("Historical supplemental comparison failures</dt><dd>1", result)
        self.assertIn("Failures with unverified reviewer identity</dt><dd>3", result)
        self.assertIn("Current base comparison failure record", result)

    def test_pass_without_verified_current_comparison_does_not_claim_retest(self):
        view = self.view()
        view.update(status="HISTORICAL_ONLY", scopedVerdict="PASS", previous=[dict(
            commit="c" * 40, decision="FAIL")])
        result = self.result(view)
        self.assertIn("Latest base comparison retest unverified", result)
        self.assertNotIn("Latest base comparison retest passed", result)
        self.assertIn("Confirmed independent findings</dt><dd>0", result)

    def test_execution_error_and_incomplete_case_are_not_called_case_failures(self):
        view = self.view()
        view["attempts"] = [dict(state="EXECUTION_FAILED", challenge="d" * 64)]
        view["businessObligations"]["obligations"] = [dict(id="case_1", status="BLOCKED")]
        result = self.result(view)
        self.assertIn("Execution errors</dt><dd>1", result)
        self.assertIn("Current blocked or unverified cases</dt><dd>1", result)
        self.assertIn("Current failed cases</dt><dd>0", result)
        self.assertIn("Confirmed independent findings</dt><dd>0", result)


if __name__ == "__main__":
    unittest.main()
