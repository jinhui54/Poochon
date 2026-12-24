"""Read-only current quality report regressions through the installed CLI surface."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOM = Path(__file__).resolve().parents[1] / "poochon" / "room.py"
sys.path.insert(0, str(ROOM.parent))
from display import render_current_quality, render_obligation_artifact


class CurrentQualityRendererTest(unittest.TestCase):
    def model(self):
        candidate = dict(commit="a" * 40, tree="b" * 40)
        older = dict(commit="c" * 40, tree="d" * 40)
        accepted = dict(pin="e" * 64, candidate=candidate, revision=2, challenge="f" * 64,
                        evidenceState="ADMITTED", decision="PASS", review="Current independent receipt.",
                        restrictions="Test used an isolated database.", checks=[
                            dict(name="click_count", expected=1, actual=1, status="PASS")])
        previous_failure = dict(pin="1" * 64, candidate=older, revision=1, challenge="2" * 64,
                                evidenceState="ADMITTED", decision="FAIL", review="The original notice was missing.",
                                checks=[dict(name="click_count", expected=1, actual=0, status="FAIL")])
        unadmitted = dict(accepted, pin="3" * 64, revision=1, decision="PASS",
                          checks=[dict(name="stale_only_assertion", expected=True, actual=True, status="PASS")])
        eligible = dict(id="single_click", case=dict(id="C-01", type="E2E"), scopeStatus="REQUIRED",
                        scopeReason="First interaction is mandatory.", objective="Send exactly one notice.",
                        required=True, target=candidate, revision=2, challenge="f" * 64, registered=True,
                        status="PASS", reason="ADMITTED_EVIDENCE", evidencePolicy=dict(environment="ISOLATED"),
                        oracle=dict(values=dict(click_count=1)), admittedPins=[accepted["pin"]],
                        receipts=[previous_failure, unadmitted, accepted], sourceRefs=["Requirement <A>"],
                        steps=["Open the project in a fresh browser."])
        blocked = dict(id="live_view", case=dict(id="C-02", type="API"), scopeStatus="REQUIRED",
                       scopeReason="Verify the authorized customer entry.", objective="Read a customer view.",
                       required=True, target=candidate, registered=True, status="BLOCKED", environment="PRODUCTION",
                       reason="PRODUCTION_AUTHORITY_UNVERIFIED", admittedPins=[], receipts=[],
                       oracle=dict(values=dict(unfrozen_placeholder=True)))
        deferred = dict(id="optional_layout", case=dict(id="C-03", type="VISUAL"), scopeStatus="DEFERRED",
                        scopeReason="Deferred for this review.", objective="Compare another layout.",
                        required=False, target=candidate, registered=True, status="DEFERRED",
                        reason="Deferred for this review.", admittedPins=[], receipts=[])
        disposition = dict(status="DEFERRED", reason="Preserve the earlier comparison.", sourceRefs=["Scope §2"])
        return dict(
            mission="fixture", candidate=candidate, request="Confirm the customer journey.",
            status="DESIGN_RECEIVED", verdict="PARTIAL", executionStatus="PARTIALLY_EXECUTED", acceptance="OPEN",
            planSnapshot="7" * 64, assuranceSnapshot="8" * 64,
            businessObligations=dict(candidate=candidate, verdict="PARTIAL", openScope=False,
                                     declaredRequired=["single_click", "live_view"], obligations=[eligible, blocked, deferred],
                                     scope=dict(revision=2, pin="4" * 64, candidateBound=True, legacyDisposition=disposition),
                                     scopeHistory=[dict(revision=1, pin="5" * 64, target=older,
                                                        declaredRequired=["single_click"], legacyDisposition=disposition)],
                                     history=[dict(eligible, revision=1, target=older,
                                                   admittedPins=[], receipts=[previous_failure])]),
            legacyComparison=dict(status="OPEN", reason="Earlier candidate only."),
            reviewerHistory=[{"from": "reviewer-first", "to": "reviewer-current", "target": candidate}],
            missionHandoff=dict(state="PARTIALLY_EXECUTED", nextAction="Confirm authority before reading C-02.",
                                tasks=[dict(id="live_view", caseId="C-02", candidate=candidate, role="REVIEWER",
                                            dependsOn=["permission"], expected="Read a customer view.", phase="BLOCKED",
                                            recovery="READ_CURRENT_STATE_BEFORE_EXECUTION")]),
            artifactLinks=[dict(label="Current plan", kind="TEST_PLAN", available=True,
                                href="file:///tmp/approved-plan.html"),
                           dict(label="Current evidence", kind="EXECUTION_EVIDENCE", available=True,
                                href="file:///tmp/approved-evidence.html")],
        )

    def test_mission_case_changes_link_to_cases_and_keep_project_library_separate(self):
        view = self.model()
        projection = view['businessObligations']
        projection['scopeCaseChanges'] = {'C-02': 'FIRST_IN_MISSION'}
        for request, heading, first, unknown, versions, library, command in (
                ('Check the workflow.', 'Mission case changes', 'First in this Mission 1', 'Change unknown 2',
                 'Case definition version unknown · Obligation revision 2', 'View project test library',
                 '$poochon Show my test library'),
                ('核验本次交付。', '本次验收案例变动', '首次纳入本次验收 1', '变动待确认 2',
                 '案例定义版本未知 · 义务修订 2', '查看项目案例库', '$poochon 显示我的测试案例库')):
            with self.subTest(request=request):
                view['request'] = request
                page = render_current_quality(view)
                summary = page.split(f'<h2>{heading}</h2>', 1)[1].split('</section>', 1)[0]
                for label in (first, unknown, versions, library, command):
                    self.assertIn(label, summary)
                for label in (("选入必验范围", "有本轮执行回执", "早期回执已读回", "本轮证据已接纳",
                               "本轮执行待确认", "本轮延后") if request.startswith('核验') else
                              ("Required in current scope", "Current execution receipt recorded",
                               "Earlier evidence read back", "Current evidence admitted",
                               "Current execution unconfirmed", "Deferred in current scope")):
                    self.assertIn(label, summary)
                self.assertIn('href="#report-case-0">C-02', summary)
                self.assertIn('id="report-case-0"', page)
                self.assertNotIn('0 · ', summary)
        projection['scope']['candidateBound'] = False
        view['request'] = 'Check the workflow.'
        page = render_current_quality(view)
        self.assertIn('Scope for the current candidate is unconfirmed.', page)
        self.assertIn('Change unknown 3', page)
        self.assertNotIn('First in this Mission 1', page)
        self.assertIn('Current scope selection unconfirmed', page)
        self.assertNotIn('Current evidence admitted</li>', page)

    def test_added_value_separates_counts_from_missing_comparator_in_both_languages(self):
        view = self.model()
        projection = view["businessObligations"]
        row = projection["obligations"][0]
        row["receipts"].append(dict(row["receipts"][-1], pin="7" * 64, evidenceState="EXPIRED"))
        view.update(processFacts=[dict(id="QI06", role="HOST", state="RECORDED", detail="Ran in the host.")],
                    context=dict(contributions=["Developer baseline zero."]))
        for request, heading, counts, baseline in (
                ("Check the workflow.", "Poochon Added Value",
                 ["Structured case definitions unavailable", "Required or optional 2",
                  "With current execution receipts 1", "With admitted evidence 1",
                  "Earlier result receipts read back separately 2"],
                 "Developer self-test baseline for this revision is unknown."),
                ("核验本次交付。", "Poochon 增量价值",
                 ["选入必验或可选 2", "有本轮执行回执 1", "有已接纳证据 1", "另读回 2 份早期结果"],
                 "同版本开发自测基线未知。")):
            with self.subTest(request=request):
                view.update(request=request)
                page = render_current_quality(view)
                self.assertEqual(page.count(f"<h2>{heading}</h2>"), 1)
                section = page.split(f"<h2>{heading}</h2>")[1].split("</section>")[0]
                self.assertLess(section.index("Send exactly one notice."), section.index(baseline))
                for label in counts:
                    self.assertIn(label, section)
                self.assertNotIn("Developer baseline zero", section)
                self.assertNotIn("Private QI", section)
                guidance = ("which cases need retesting and why others were excluded"
                            if heading == "Poochon Added Value" else "需要复验的案例和排除原因")
                self.assertIn(guidance, page)
                self.assertNotIn("--check-assets", page)

        view["request"] = "Check the workflow."
        row.update(status="NOT_VERIFIED", reason="EVIDENCE_EXPIRED", admittedPins=[])
        section = render_current_quality(view).split("Poochon Added Value</h2>")[1].split("</section>")[0]
        self.assertIn("With current execution receipts 1", section)
        self.assertIn("With admitted evidence 0", section)
        self.assertNotIn("Independently checked", section)
        projection["scope"]["candidateBound"] = False
        section = render_current_quality(view).split("Poochon Added Value</h2>")[1].split("</section>")[0]
        self.assertIn("No verified independent conclusion", section)
        self.assertNotIn("With current execution receipts", section)

    def test_added_value_only_credits_current_confirmed_impacts(self):
        view = self.model()
        projection = view["businessObligations"]
        row = projection["obligations"][0]
        current = row["receipts"][-1]
        current.update(decision="FAIL", checks=[dict(name="click_count", expected=1, actual=0, status="FAIL")])
        row.update(status="FAIL", reason="ADMITTED_FAILURE")
        finding = dict(id="F-01", title="Notice <missing>", state="OPEN", receipt=current["pin"])
        projection["findings"] = [finding, finding, dict(finding, id="F-02", state="REVIEW_REQUIRED"),
                                  dict(finding, id="F-03", title="Earlier failure", receipt="1" * 64)]
        def section():
            return render_current_quality(view).split("Poochon Added Value</h2>")[1].split("</section>")[0]
        self.assertIn("Confirmed open on this revision 1 · Notice &lt;missing&gt;", section())
        self.assertNotIn("Earlier failure", section())
        row.update(reason="CONFLICT")
        self.assertNotIn("Confirmed open", section())
        row.update(reason="ADMITTED_FAILURE")
        current.update(disposition="MEASUREMENT_ERROR")
        self.assertNotIn("Confirmed open", section())
        current.update(decision="PASS", disposition=None)
        row.update(reason="ADMITTED_EVIDENCE", status="PASS")
        finding.update(state="RESOLVED", currentApplicability="APPLICABLE", repairReceipt=current["pin"])
        self.assertIn("Repairs verified on this revision 1", section())
        finding.update(currentApplicability="UNKNOWN")
        self.assertNotIn("Repairs verified on this revision", section())

    def test_completed_scope_progress_does_not_repeat_the_pre_scope_design_stage(self):
        for verdict in ("PASS", "FAIL"):
            view = self.model()
            view.update(status="AWAITING_LOCAL_DESIGN", executionStatus="COMPLETED", verdict=verdict)
            view["missionHandoff"].update(state="COMPLETED")
            view["businessObligations"]["obligations"] = view["businessObligations"]["obligations"][:1]
            page = render_current_quality(view)
            self.assertNotIn("Awaiting local design", page)
            self.assertIn("<dt>Progress</dt><dd><span", page)
            self.assertIn("Execution complete", page.split("<dt>Progress</dt>", 1)[1].split("</dd>")[0])
        view.update(status="EVIDENCE_UNAVAILABLE")
        unavailable = render_current_quality(view)
        self.assertIn("Evidence unavailable", unavailable)
        self.assertIn("Check the unavailable evidence originals", unavailable)
        self.assertNotIn("Confirm authority before reading C-02.", unavailable)
        # A pre-scope design really can still be pending.
        view = dict(status="AWAITING_LOCAL_DESIGN", verdict="NOT_VERIFIED", request="Check delivery.")
        self.assertIn("Awaiting local design", render_current_quality(view))

    def test_missing_receipt_does_not_establish_absence_of_host_execution(self):
        import session
        view = self.model()
        projection = view["businessObligations"]
        frozen = dict(projection["obligations"][0], status="NOT_RUN", reason="READY_NOT_ATTEMPTED",
                      admittedPins=[], receipts=[])
        projection.update(obligations=[frozen], declaredRequired=[frozen["id"]], verdict="NOT_VERIFIED")
        view.update(status="AWAITING_LOCAL_DESIGN", missionVerdict="NOT_VERIFIED", verdict="NOT_VERIFIED")
        handoff = session.assurance_handoff(view, projection, dict(status="NONE"))
        self.assertEqual(handoff["tasks"][0]["recovery"], "RECOVER_EXISTING_EVIDENCE_FIRST")
        self.assertEqual(handoff["state"], "NOT_STARTED")
        view.update(missionHandoff=handoff, executionStatus=handoff["state"])
        for request in ("Check the workflow.", "核验用户流程。"):
            view.update(request=request, historicalContext=dict(observed=["Unverified host notes."]))
            page = render_current_quality(view)
            for phrase in ("RUN_FROZEN_CASE", "Not started", "未执行 1", "Ready not attempted", "Not run", "NOT_STARTED", "NOT_RUN"):
                self.assertNotIn(phrase, page)
            if request == "核验用户流程。":
                self.assertIn("暂无执行回执", page)
                self.assertIn("先核对宿主进程和原始输出", page)
                self.assertIn("只有确认尚未运行且已有授权时才执行", page)
                self.assertNotIn("No execution receipt", page)
            else:
                self.assertIn("No execution receipt", page)
                self.assertIn("Check existing", page)
                self.assertIn("Run only if confirmed unstarted and authorized", page)
            self.assertEqual(frozen["status"], "NOT_RUN")
            self.assertEqual(frozen["admittedPins"], [])

    def test_recorded_through_uses_formal_events_without_promoting_historical_evidence(self):
        import session
        scope = dict(registeredAt="2026-01-01T08:00:00Z")
        row = dict(frozenAt="2026-01-01T10:01:15+02:00", admittedPins=[], receipts=[])
        projection = dict(scope=scope, obligations=[row])
        result = dict(businessObligations=projection)
        self.assertEqual(session.quality_process(result)[2], row["frozenAt"])
        old = dict(pin="z", checkedAt="2026-01-01T08:02:00Z", observedAt="2030-01-01T00:00:00Z")
        projection.update(history=[dict(row, receipts=[old])], obligations=[])
        facts, timing, cutoff = session.quality_process(result)
        self.assertEqual(cutoff, old["checkedAt"])
        self.assertFalse(any(f["role"] == "HOST" for f in facts))
        self.assertFalse(timing)
        projection["obligations"] = [dict(planFreeze=dict(frozenAt="2026-01-01T08:03:20Z"))]
        self.assertEqual(session.quality_process(result)[2], "2026-01-01T08:03:20Z")
        self.assertIsNone(session.quality_process({})[2])

    def test_incomplete_or_conflicting_remote_state_does_not_imply_zero_new_requests(self):
        import session
        for evidence in (
            dict(remote="NOT_CALLED"),
            dict(remote="NOT_CALLED", dispatch="CLAIMED"),
            dict(remote="UNKNOWN", dispatch="NOT_SENT"),
            dict(remote="NOT_CALLED", dispatch="NOT_SENT", remoteAttempt=dict(outcome="UNKNOWN")),
            dict(remote="NOT_CALLED", dispatch="NOT_SENT", qiInvocation=dict(request="DESIGN_POST_ATTEMPTED")),
            dict(remote="NOT_CALLED", dispatch="NOT_SENT", qualityDesign=dict(source="REMOTE_QI")),
        ):
            with self.subTest(evidence=evidence):
                facts, timing, _ = session.quality_process(dict(reviewMode="LOCAL_REVIEW", **evidence))
                self.assertNotIn("Remote QI requests for this report", [item["label"] for item in timing])
                self.assertFalse(any(fact["state"] == "NOT_RUN" for fact in facts))

    def test_professional_scope_attribution_requires_current_candidate_binding(self):
        import session
        projection = dict(
            scope=dict(candidateBound=True, reviewer="reviewer", reviewWitness="1" * 64),
            professional=dict(requirements=dict(registered=2), coreRisks=dict(registered=1), strategy="FOCUSED"),
        )
        result = dict(businessObligations=projection, reviewMode="LOCAL_REVIEW", remote="NOT_CALLED", dispatch="NOT_SENT")
        for bound in (True, False):
            with self.subTest(bound=bound):
                projection["scope"]["candidateBound"] = bound
                facts, _, _ = session.quality_process(result)
                self.assertEqual([item["id"] for item in facts if item["role"] == "REVIEWER"],
                                 ["QI01", "QI03", "QI04"] if bound else [])
                self.assertEqual([(item["id"], item["state"]) for item in facts if item["role"] == "PRIVATE_QI"],
                                 [("QI04", "NOT_RUN")])

    def test_paired_check_needs_evidence_lookup_in_both_languages(self):
        for request, prompt in (("Check delivery.", "Check existing host runs"),
                                ("检查送达状态。", "先核对宿主")):
            page = render_current_quality(dict(request=request, status="AWAITING_EVIDENCE",
                                               verdict="NOT_VERIFIED", acceptance="OPEN", attachmentGaps=[]))
            self.assertIn(prompt, page.split('<div id="work">')[0])
            self.assertNotIn("Run the frozen tests", page)

    def test_summary_uses_only_current_receipts_and_keeps_historical_failure(self):
        page = render_current_quality(self.model())
        results, process = page.split('<div id="work">', 1)
        self.assertIn('id="results" checked', results)
        self.assertIn('id="process"', results)
        self.assertLess(results.index("Partially executed"), results.index("Current acceptance cases"))
        self.assertIn("Awaiting business acceptance", results)
        self.assertIn("Confirm authority before reading C-02.", results)
        self.assertIn('href="file:///tmp/approved-plan.html"', results)
        self.assertIn('href="file:///tmp/approved-evidence.html"', results)
        self.assertIn("C-01 · Send exactly one notice.", results)
        self.assertIn("End-to-end · Test plan version 2 · Isolated environment", results)
        self.assertIn("C-02 · Read a customer view.", results)
        self.assertIn("Production", results)
        self.assertIn("C-03 · Compare another layout.", results)
        self.assertIn("<h3>Assertions</h3>", results)
        self.assertIn("1 measured / 1 frozen", results)
        self.assertIn("Outstanding required cases</h3><ul class=\"lines\"><li>C-02 · Read a customer view.", results)
        self.assertIn("Required cases</dt><dd>2", results)
        self.assertIn("Obligations with admitted evidence</dt><dd>1", results)
        self.assertIn('<th scope="row">Click count</th><td>1</td><td>1</td>', results)
        self.assertIn("The original notice was missing.", results)
        self.assertNotIn("stale_only_assertion", results)
        self.assertNotIn("unfrozen_placeholder", results)
        self.assertIn("Continuation", process)
        self.assertIn("permission", process)
        self.assertIn("Requirement &lt;A&gt;", process)
        self.assertIn("stale_only_assertion", process)
        self.assertIn("Historical assertions", process)
        self.assertIn("Reviewer continuation history", process)
        self.assertIn("reviewer-first", process)
        self.assertIn("Preserve the earlier comparison.", process)

    def test_two_comparison_cases_show_six_observations_and_preserve_exact_evidence(self):
        fields = {"notice_sent_expected": True, "record_visible_expected": True, "duplicate_created": False}
        view = dict(
            request="Confirm exactly one notice before going live.\nUse a separate readback.",
            candidate=dict(commit="9" * 40, tree="8" * 40),
            status="INDEPENDENT_COMPARISON", verdict="FAIL", scopedVerdict="FAIL", acceptance="OPEN",
            comparisonDesign=dict(control="Start with a <new> submission.", variant="Replay the same submission."),
            execution=dict(command="test-project --local", count=1, rawSha256="7" * 64,
                           readbackSha256="6" * 64, review="Independent reviewer checked both branches."),
            checks=[
                dict(name=f"{prefix} · {name}", expected=str(expected),
                     actual=str(not expected if (mismatch := prefix == "变体" and name == "duplicate_created") else expected),
                     status="FAIL" if mismatch else "PASS")
                for prefix in ("对照", "变体")
                for name, expected in fields.items()
            ],
        )
        results, process = render_current_quality(view).split('<div id="work">', 1)
        self.assertIn('<html lang="en">', results)
        self.assertIn('for="results">Test Results</label>', results)
        self.assertIn('for="process">Quality Process</label>', results)
        self.assertIn("2 executed comparison cases</strong> · 6 recorded observations", results)
        self.assertIn("Comparison observations</strong>5 of 6 matched", results)
        self.assertIn("Required cases</strong>Full scope unconfirmed", results)
        self.assertLess(results.index("Comparison observations"), results.index("Release recommendation"))
        self.assertEqual(2, results.count('<caption>Recorded observations</caption>'))
        self.assertIn("Start with a &lt;new&gt; submission.", results)
        self.assertIn("Replay the same submission.", results)
        self.assertIn("3 of 3 recorded observations matched", results)
        self.assertIn("2 of 3 recorded observations matched", results)
        self.assertIn("Notice sent</th><td>True</td><td>True</td><td>Matched", results)
        self.assertIn("Duplicate created</th><td>False</td><td>True</td><td>Differed", results)
        self.assertIn("Full acceptance scope is unconfirmed.", results)
        self.assertIn("Hold release. Fix the verified discrepancy", results)
        self.assertNotIn("Required cases</dt>", results)
        self.assertNotIn("notice_sent_expected", results)
        self.assertNotIn(view["candidate"]["commit"], results)
        self.assertIn(view["candidate"]["commit"], process)
        self.assertIn("Control · notice_sent_expected", process)
        self.assertIn("Variant · duplicate_created", process)
        self.assertNotIn("对照 ·", process)
        self.assertNotIn("变体 ·", process)
        self.assertIn("对照 · notice_sent_expected", [check["name"] for check in view["checks"]])
        self.assertIn("Use a separate readback.", process)
        self.assertIn("Executed command</dt><dd>test-project --local", process)
        self.assertIn("Completed cases reported by the host runner</dt><dd>1", process)
        self.assertIn("Independent readback SHA-256</dt><dd>" + "6" * 64, process)
        self.assertIn("Independent reviewer checked both branches.", process)

    def test_linked_documents_follow_the_request_and_preserve_originals(self):
        view = self.model()
        frozen = view["businessObligations"]["obligations"][0]
        frozen["oracle"] = dict(control=dict(stays_empty=False), variant=dict(stays_empty=True))
        view["links"] = [dict(kind="EXECUTION_EVIDENCE", label="Original trace",
                              href="file:///tmp/run.log", available=True, sha256="0" * 64)]
        before = json.dumps(view, sort_keys=True)
        plan = render_obligation_artifact(view, "TEST_PLAN")
        evidence = render_obligation_artifact(view, "EXECUTION_EVIDENCE")
        for page in (plan, evidence):
            self.assertIn('<html lang="en">', page)
            self.assertIn("Test plan version 2", page)
            self.assertIn("Acceptance scope history", page)
            self.assertIn("Required case count", page)
            self.assertIn("Historical version", page)
            self.assertNotRegex(page, r"[\u3400-\u9fff]")
        self.assertIn("Open the project in a fresh browser.", plan)
        self.assertIn("Requirement &lt;A&gt;", plan)
        self.assertNotIn("run.log", plan)
        self.assertNotIn("Current independent receipt.", plan)
        self.assertIn("Control · Stays empty", evidence)
        self.assertIn("Variant · Stays empty", evidence)
        self.assertIn("Unmeasured", evidence)
        self.assertIn('href="file:///tmp/run.log"', evidence)
        self.assertIn("Current independent receipt.", evidence)
        self.assertEqual(before, json.dumps(view, sort_keys=True))
        # Never translate or replace user-authored facts, even when they resemble UI labels.
        frozen["steps"] = ["原始验收请求 <原件>"]
        for request, lang, label in (("Verify the workflow.", "en", "Original acceptance request"),
                                     ("核查预约提醒流程。", "zh-CN", "原始验收请求")):
            localized = dict(view, request=request)
            docs = [render_obligation_artifact(localized, kind) for kind in ("TEST_PLAN", "EXECUTION_EVIDENCE")]
            for page in docs:
                self.assertIn(f'<html lang="{lang}">', page)
            self.assertIn(label, docs[0])
            self.assertIn("原始验收请求 &lt;原件&gt;", docs[0])
            self.assertIn("Current independent receipt.", docs[1])
            self.assertIn('href="file:///tmp/run.log"', docs[1])

    def test_evidence_and_report_change_without_rewriting_the_frozen_plan(self):
        view = self.model()
        plan = render_obligation_artifact(view, "TEST_PLAN")
        evidence = render_obligation_artifact(view, "EXECUTION_EVIDENCE")
        self.assertIn("C-01 · Send exactly one notice.", plan)
        self.assertIn("Open the project in a fresh browser.", plan)
        self.assertNotIn("Current independent receipt.", plan)
        self.assertNotIn("待业务验收", plan)
        self.assertIn("Current independent receipt.", evidence)
        self.assertIn("Historical assertions", evidence)
        zh = dict(view, request="核对相同要求及历史执行。")
        self.assertIn("历史断言", render_obligation_artifact(zh, "EXECUTION_EVIDENCE"))

        row = view["businessObligations"]["obligations"][0]
        row["status"] = "NOT_VERIFIED"
        row["reason"] = "EVIDENCE_EXPIRED"
        row["admittedPins"].clear()
        row["receipts"][-1]["evidenceState"] = "EXPIRED"
        view["businessObligations"]["verdict"] = "NOT_VERIFIED"
        view.update(verdict="NOT_VERIFIED", assuranceSnapshot="9" * 64)
        self.assertEqual(plan, render_obligation_artifact(view, "TEST_PLAN"))
        self.assertNotEqual(evidence, render_obligation_artifact(view, "EXECUTION_EVIDENCE"))
        results = render_current_quality(view).split('<div id="work">', 1)[0]
        self.assertIn("0 measured / 1 frozen", results)
        self.assertIn("Unmeasured", results)
        self.assertIn("Evidence expired and awaits review", results)

    def test_opposing_current_receipts_count_one_assertion_and_show_the_conflict(self):
        view = self.model()
        row = view["businessObligations"]["obligations"][0]
        current_failure = dict(row["receipts"][-1], pin="6" * 64, decision="FAIL",
                               checks=[dict(name="click_count", expected=1, actual=0, status="FAIL")])
        row["receipts"].append(current_failure)
        row["admittedPins"].append(current_failure["pin"])
        row.update(status="FAIL", reason="CONFLICT")
        view.update(verdict="FAIL", executionStatus="COMPLETED")
        results = render_current_quality(view).split('<div id="work">', 1)[0]
        self.assertIn("1 measured / 1 frozen", results)
        self.assertIn("0 passed · 0 failed · 1 conflicted", results)
        self.assertIn("<td>1<br>0</td>", results)
        self.assertIn("Execution complete", results)
        self.assertIn("Awaiting business acceptance", results)
        self.assertIn("Independent evidence conflicts for", results)
        self.assertIn("Hold release until the independent reviewer resolves the conflicting evidence", results)
        self.assertNotIn("Fix the verified discrepancy", results)
        zh = render_current_quality(dict(view, request="核对同一版本的验收证据。")).split('<div id="work">', 1)[0]
        self.assertIn("同一版本的独立证据有冲突", zh)
        self.assertIn("暂缓交付，先由独立评审核清冲突证据", zh)

        required_failure = dict(row, id="second_workflow", reason="ADMITTED_FAILURE",
                                case=dict(row["case"], id="second_workflow"))
        view["businessObligations"]["obligations"].append(required_failure)
        results = render_current_quality(view).split('<div id="work">', 1)[0]
        self.assertNotIn("the confirmed required failures are fixed and retested", results)
        view["businessObligations"]["findings"] = [dict(id="cause", state="OPEN", caseId="second_workflow",
            receipt=current_failure["pin"], title="Confirmed cause", cause="Independent cause review.")]
        results = render_current_quality(view).split('<div id="work">', 1)[0]
        self.assertIn("resolves the conflicting evidence and the confirmed required failures are fixed and retested",
                      results)

    def measurement_correction(self):
        view = self.model()
        projection = view['businessObligations']
        row = projection['obligations'][0]
        accepted = row['receipts'][-1]
        original = dict(accepted, pin='6' * 64, decision='FAIL',
                        review='First observation used the stale counter.',
                        checks=[dict(name='click_count', expected=1, actual=0, status='FAIL')])
        row['receipts'].insert(-1, original)
        correction = dict(kind='TEST_MEASUREMENT_ERROR', obligation=row['id'], failure=original['pin'],
                          replacement=accepted['pin'], assertions=['click_count'],
                          reason='The counter targeted <another element>.', status='APPLIED',
                          reviewer='independent-reviewer', registeredAt='2026-12-22T13:00:00Z',
                          scopePin=projection['scope']['pin'])
        projection['measurementCorrections'] = [correction]
        return view, row, original, correction

    def test_applied_measurement_correction_preserves_original_without_current_failure_credit(self):
        view, row, original, correction = self.measurement_correction()
        view['businessObligations']['history'][0]['receipts'].append(dict(original))
        original['disposition'] = 'MEASUREMENT_ERROR'
        for request, section, status, disposition, observed in (
                ('Check the workflow.', 'Test measurement corrections', 'Applied to current evidence',
                 'Excluded from current assertions by a measurement correction', 'Original measurements'),
                ('核验本次交付。', '测试测量更正', '本轮已生效', '因测试测量更正，不计入当前断言', '原始测量')):
            with self.subTest(request=request):
                view['request'] = request
                results, process = render_current_quality(view).split('<div id="work">', 1)
                evidence = render_obligation_artifact(view, 'EXECUTION_EVIDENCE')
                plan = render_obligation_artifact(view, 'TEST_PLAN')
                for page in (results, evidence):
                    self.assertIn(f'<h2>{section}</h2>', page)
                    self.assertIn(status, page)
                    self.assertIn('The counter targeted &lt;another element&gt;.', page)
                    self.assertIn(correction['replacement'], page)
                self.assertNotIn(section, plan)
                self.assertNotIn(original['review'], results)
                for page in (process, evidence):
                    self.assertIn(original['review'], page)
                    self.assertIn(original['pin'], page)
                    self.assertIn(disposition, page)
                    self.assertIn(observed, page)
                    self.assertRegex(page, r'<span class="code">FAIL</span>.*?First observation used the stale counter\.'
                                           r'.*?<dt>(?:Measured actual|本轮实测)</dt><dd>0</dd>')
        view['request'] = 'Check the workflow.'
        results = render_current_quality(view).split('<div id="work">', 1)[0]
        self.assertIn('1 measured / 1 frozen', results)
        self.assertIn('1 passed · 0 failed · 0 conflicted', results)
        self.assertIn('Retained case failure receipts</dt><dd>1', results)
        self.assertIn('Confirmed defects</dt><dd>0', results)

    def test_unverified_or_historical_correction_does_not_hide_a_current_conflict(self):
        view, row, original, correction = self.measurement_correction()
        row['admittedPins'].append(original['pin'])
        row.update(status='FAIL', reason='CONFLICT')
        view.update(verdict='FAIL', executionStatus='COMPLETED')
        for status, label in (('UNVERIFIED', 'Evidence needs review'), ('HISTORICAL', 'Historical correction')):
            with self.subTest(status=status):
                correction['status'] = status
                results, process = render_current_quality(view).split('<div id="work">', 1)
                self.assertIn(label, results)
                self.assertIn('0 passed · 0 failed · 1 conflicted', results)
                self.assertIn('Independent evidence conflicts for', results)
                self.assertNotIn('Excluded from current assertions', process)
        original['disposition'] = 'MEASUREMENT_ERROR'
        correction['status'] = 'APPLIED'
        later_failure = dict(original, pin='9' * 64, review='A different failure still applies.')
        del later_failure['disposition']
        row['admittedPins'] = [correction['replacement'], later_failure['pin']]
        row['receipts'].append(later_failure)
        results = render_current_quality(view).split('<div id="work">', 1)[0]
        self.assertIn('Applied to current evidence', results)
        self.assertIn('0 passed · 0 failed · 1 conflicted', results)
        self.assertIn('Independent evidence conflicts for', results)
        self.assertIn('A different failure still applies.', results)

    def test_sidecar_defect_and_coverage_claims_need_available_sources(self):
        view = self.model()
        view["context"] = dict(defects=["Mobile confirmation was clipped."], engineering=["Executed isolated UI tests."],
                               coverageMetrics=["Selected fixture measured branch A."],
                               qiCapabilities=["QI03: Chose the clipped confirmation risk.", "QI99: Not a capability."])
        view["links"] = [dict(label="Authorized source", kind="REFERENCE", available=False, href=None)]
        page = render_current_quality(view)
        self.assertIn("The total number of defects is unknown", page)
        self.assertIn("Code coverage is unknown", page)
        self.assertIn("QI03 · Risk selection</dt><dd>Unrecorded", page)
        self.assertNotIn("Mobile confirmation was clipped.", page)

        view["links"][0].update(available=True, href="file:///tmp/source.md")
        results, process = render_current_quality(view).split('<div id="work">', 1)
        self.assertIn("Mobile confirmation was clipped.", results)
        self.assertIn("Executed isolated UI tests.", results)
        self.assertIn("Selected fixture measured branch A.", results)
        self.assertIn('href="file:///tmp/source.md"', results)
        self.assertIn("Chose the clipped confirmation risk.", process)
        self.assertIn("QI04 · Test strategy</dt><dd>Unrecorded", process)
        self.assertNotIn("Not a capability.", process)

    def test_historical_presentation_is_folded_and_cannot_drive_current_status(self):
        view = self.model()
        view.pop("missionHandoff")
        view["historicalContext"] = dict(
            candidate=view["businessObligations"]["history"][0]["target"],
            asOf="2026-12-20T11:00:00Z",
            observed=["Old conclusion only."],
            businessBlockers=["Old funding blocker."],
            productBlockers=["Old adapter blocker."],
            timing=["An old design measurement."],
        )
        old_plan = "file:///tmp/old-plan.md"
        view["links"] = [dict(label="Old plan", kind="TEST_PLAN", available=True, href=old_plan)]
        view["legacy"] = "file:///tmp/old-report.html"
        results, process = render_current_quality(view).split('<div id="work">', 1)
        self.assertIn("Resolve the listed blockers or invalid evidence for required cases", results)
        self.assertIn("Outstanding required cases</h3><ul class=\"lines\"><li>C-02 · Read a customer view.", results)
        for old_claim in ("Old conclusion only.", "Old funding blocker.", "Old adapter blocker.",
                          "An old design measurement."):
            self.assertNotIn(old_claim, results)
            self.assertIn(old_claim, process)
        self.assertIn("<details><summary>Historical supplemental records</summary>", process)
        self.assertIn("Recorded at</dt><dd>2026-12-20T11:00:00Z", process)
        for link in (old_plan, view["legacy"]):
            self.assertNotIn(link, results)
            self.assertEqual(1, process.count(link))
            self.assertIn(link, process.split("Historical supplemental records</summary>", 1)[1].split("</section>", 1)[0])

    def test_structured_findings_count_distinct_reviewed_records_and_show_resolution(self):
        view = self.model()
        row = view["businessObligations"]["history"][0]
        observed = dict(id="F-01", caseId="C-01", title="Missing <notice>",
                        cause="The checked path omitted it.", receipt=row["receipts"][0]["pin"],
                        candidate=row["target"], state="RESOLVED")
        open_finding = dict(id="F-02", caseId="C-02", title="Revoked customer view",
                            cause="The view was missing in independent readback.",
                            receipt="9" * 64, candidate=view["candidate"], state="OPEN")
        missing_original = dict(id="F-03", caseId="C-03", title="Old unavailable measurement",
                                cause="The historical original was independently reviewed.",
                                receipt="6" * 64, candidate=row["target"], state="REVIEW_REQUIRED")
        view["businessObligations"]["findings"] = [observed, observed, open_finding, missing_original]
        view["context"] = {"defects": ["A supplemental observation."]}
        view["links"] = [dict(label="Available support", kind="REFERENCE", available=True,
                              href="file:///tmp/source.md")]
        results = render_current_quality(view).split('<div id="work">', 1)[0]
        self.assertIn("The total number of defects is unknown", results)
        self.assertIn("Confirmed defects</dt><dd>2", results)
        self.assertIn("Resolved</dt><dd>1", results)
        self.assertIn("Open</dt><dd>1", results)
        self.assertIn("Historical findings awaiting review</dt><dd>1", results)
        self.assertIn("F-03 · Old unavailable measurement", results)
        self.assertEqual(1, results.count("F-01 · Missing &lt;notice&gt;"))
        self.assertIn("Resolved on retest", results)
        self.assertIn("Open</dd>", results)
        self.assertIn(row["receipts"][0]["pin"], results)
        self.assertIn("A supplemental observation.", results)

    def test_native_process_facts_keep_historical_roles_and_timing_distinct(self):
        view = self.model()
        view.update(designReceipt=dict(source="REMOTE_QI", risk="Earlier risk.", oracle="Compare two views.",
                                       latencyMs=135), processFacts=[
            dict(id="QI04", role="PRIVATE_QI", state="HISTORY_REUSED", detail="Prior strategy reused."),
            dict(id="QI05", role="REVIEWER", state="CURRENT", detail="Froze <expected>."),
            dict(id="QI06", role="HOST", state="RECORDED", detail="Ran a tracked fixture."),
            dict(id="QI08", role="PUBLIC_CLIENT", state="NOT_RUN", detail="No new model request."),
        ], processTiming=[
            dict(label="Historical design duration", value=135, unit="ms"),
            dict(label="Isolated test duration", value=2.75, unit="seconds"),
            dict(label="Total mission duration", value=None, unit="seconds"),
        ], historicalContext=dict(qiCapabilities=["QI03: Older unsupported process claim."],
                                  timing=["Obsolete exact-duration claim."]))
        results, process = render_current_quality(view).split('<div id="work">', 1)
        self.assertNotIn("Prior strategy reused.", results)
        self.assertIn("Private QI · Reused historical record · Prior strategy reused.", process)
        self.assertIn("Independent reviewer · Current · Froze &lt;expected&gt;.", process)
        self.assertIn("Execution host · Recorded · Ran a tracked fixture.", process)
        self.assertIn("Poochon client · Not executed · No new model request.", process)
        self.assertIn("Historical design duration</dt><dd>135 ms", process)
        self.assertIn("Remote QI design advice (retained local receipt)", process)
        self.assertEqual(1, process.count("135 ms"))
        self.assertIn("Isolated test duration</dt><dd>2.75 seconds", process)
        self.assertIn("Total mission duration</dt><dd>Unknown", process)
        self.assertIn("QI03 · Risk selection</dt><dd>Unrecorded", process)
        self.assertGreater(process.index("Older unsupported process claim."), process.index("Historical supplemental records"))
        view["processFacts"][0]["state"] = "SERVICE_READBACK"
        recovered = render_current_quality(view)
        self.assertIn("Remote QI design advice (read back from the service)", recovered)
        self.assertIn("Read back the stored service result", recovered)
        self.assertNotIn("Remote QI design advice (retained local receipt)", recovered)

    def test_frozen_oracle_renders_without_promoting_it_to_execution(self):
        view = self.model()
        row = view["businessObligations"]["obligations"][1]
        row.update(planFreeze=dict(pin="a" * 64, reviewer="independent-freezer",
                                   frozenAt="2026-12-22T12:00:00Z",
                                   failWhen=["The role sees privileged state."],
                                   blockWhen=["There is no approved production route."]),
                   oracle=dict(values=dict(authorized_role_sees_public=True)))
        results, process = render_current_quality(view).split('<div id="work">', 1)
        plan = render_obligation_artifact(view, "TEST_PLAN")
        self.assertIn("1 measured / 2 frozen", results)
        self.assertNotIn("Required cases without a registered plan", results)
        self.assertIn("The test plan is frozen. The execution challenge is pending.", results)
        self.assertIn("Authorized role sees public</th><td>true</td><td>Unmeasured</td>", results)
        self.assertIn("Independent plan freeze", process)
        self.assertIn("Independent criteria · Readback values", process)
        self.assertIn("Independent plan freeze", plan)
        self.assertIn("Independent criteria · Readback values", plan)
        plan = render_obligation_artifact(dict(view, request="核验原始独立计划。"), "TEST_PLAN")
        self.assertIn("独立计划冻结", plan)
        self.assertIn("独立判据 · 读回值", plan)
        for page in (process, plan):
            self.assertIn("independent-freezer", page)
            self.assertIn("The role sees privileged state.", page)
            self.assertIn("There is no approved production route.", page)


class CurrentQualityReportTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), CODEX_THREAD_ID="report-fixture-owner",
                        POOCHON_OFFLINE="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                        GIT_ALLOW_PROTOCOL="")
        for command in (("init", "-q"), ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                                          "-c", "commit.gpgSign=false", "commit", "-qm", "Initial", "--allow-empty")):
            subprocess.run(["/usr/bin/git", *command], cwd=self.repo, env=self.env, check=True, capture_output=True)
        self.opened = self.cli("--begin", raw="Verify the <original> promise.")
        self.folder = Path(self.opened["request"]).parent

    def cli(self, *args, raw=None, code=0):
        completed = subprocess.run([sys.executable, "-B", str(ROOM), "project", *args], cwd=self.repo,
                                   env=self.env, input=raw, text=True, capture_output=True)
        self.assertEqual(code, completed.returncode, completed.stderr)
        return json.loads(completed.stdout) if code == 0 else completed

    def current(self, *args, **kwargs):
        return self.cli("--current-report", "--mission", self.opened["mission"], *args, **kwargs)

    def test_waiting_mission_report_is_content_addressed_without_formal_writes(self):
        original = {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file()}
        result = self.current()
        self.assertEqual((result["status"], result["verdict"]), ("LOCAL_HANDOFF", "NOT_VERIFIED"))
        self.assertEqual(result, self.current())
        receipt = result["currentReport"]
        path = Path(receipt["path"])
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), receipt["sha256"])
        page = path.read_text()
        self.assertIn("<details><summary>Original acceptance request</summary>", page)
        self.assertIn("&lt;original&gt;", page)
        self.assertNotIn("<original>", page)
        self.assertIn("Full acceptance scope is unconfirmed", page)
        self.assertIn("Total mission duration</dt><dd>Unknown", page)
        self.assertEqual(original, {name: (self.folder / name).read_bytes() for name in original})
        self.assertFalse((self.folder / "runs.json").exists())
        self.assertFalse((self.folder / "active-worktree").exists())

    def test_local_review_report_records_zero_new_remote_requests_and_preserves_prior_report(self):
        waiting_path = Path(self.current()["currentReport"]["path"])
        waiting_bytes = waiting_path.read_bytes()
        self.assertNotIn(b"Remote QI requests for this report", waiting_bytes)
        reviewer = "22222222-2222-4222-8222-222222222222"
        self.cli("--local-review", "--assign", reviewer, "--mission", self.opened["mission"])
        result = self.current()
        self.assertEqual((result["reviewMode"], result["remote"], result["dispatch"]),
                         ("LOCAL_REVIEW", "NOT_CALLED", "NOT_SENT"))
        self.assertNotIn("qiInvocation", result)
        self.assertNotIn("remoteAttempt", result)
        self.assertEqual(reviewer, result["reviewer"])
        page = Path(result["currentReport"]["path"]).read_text()
        self.assertIn("Remote QI requests for this report</dt><dd>0 calls", page)
        self.assertIn("Private QI · Not executed · This report did not request remote design.", page)
        self.assertIn("Actual cost</dt><dd>Unknown", page)
        self.assertNotIn("Original remote design attempt", page)
        self.assertEqual(waiting_bytes, waiting_path.read_bytes())

    def test_material_is_candidate_bound_and_changed_original_is_unavailable(self):
        reference = self.root / "prior-plan.md"
        reference.write_text("This is a historical plan.")
        file = self.root / "material.json"
        data = {key: self.opened[key] for key in ("mission", "requestSha256", "candidate")}
        data.update(v=1, asOf="2026-01-01T12:00:00Z", context={"observed": ["Historical intake only"]},
                    sources=[dict(label="Actual prior plan", kind="TEST_PLAN", path=str(reference),
                                  sha256=hashlib.sha256(reference.read_bytes()).hexdigest())])
        file.write_text(json.dumps(data))
        before = self.current("--report-material", str(file))
        page = Path(before["currentReport"]["path"]).read_text()
        self.assertIn(reference.as_uri(), page)
        self.assertIn("Historical intake only", page)
        self.assertIn("Supplemental material dated", page)
        self.assertIn("2026-01-01T12:00:00", page)
        self.assertNotIn("Records through 2026-01-01", page)
        reference.write_text("These bytes have changed.")
        invalid = self.current("--report-material", str(file))
        stale = Path(invalid["currentReport"]["path"]).read_text()
        self.assertEqual("NOT_VERIFIED", invalid["verdict"])
        self.assertNotIn(reference.as_uri(), stale)
        self.assertNotIn("Historical intake only", stale)
        self.assertNotEqual(before["currentReport"]["sha256"], invalid["currentReport"]["sha256"])
        data["candidate"] = {"commit":"0" * 40,"tree":"1" * 40}
        file.write_text(json.dumps(data))
        self.current("--report-material", str(file), code=2)
        self.assertFalse((self.folder / "runs.json").exists())

    def test_historical_observation_stays_outside_formal_coverage(self):
        context = {"observed": ["Historical item was stored."], "businessBlockers": ["Owner access is blocked."],
                   "notExecuted": ["The revised report was never generated."],
                   "contributions": ["Reviewer wrote the test plan."], "timing": ["Historical service took 13.26 seconds."]}
        view = dict(status="HISTORICAL_ONLY", verdict="NOT_VERIFIED", scopedVerdict="NOT_VERIFIED",
                    acceptance="OPEN", context=context, next="Run the obsolete workflow now.",
                    legacy="3" * 64 + ".html",
                    links=[dict(kind="TEST_PLAN", label="Historic plan", available=True, href="file:///tmp/plan.md")])
        page = render_current_quality(view)
        self.assertIn("Ask the business owner to resolve the recorded blockers", page)
        self.assertNotIn(view["next"], page)
        for label in ("Reported observations", "Business blockers", "Unexecuted checks"):
            self.assertIn(f"<h3>{label}</h3>", page)
        self.assertIn("These notes are outside the admitted evidence", page)
        self.assertIn("Full acceptance scope is unconfirmed", page)
        self.assertIn("Total mission duration</dt><dd>Unknown", page)
        self.assertIn("Historical service took 13.26 seconds.", page)
        self.assertLess(page.index("Test plan</h3>"), page.index("Execution evidence</h3>"))
        self.assertIn('href="file:///tmp/plan.md"', page)
        self.assertIn(f'href="{view["legacy"]}"', page)

    def test_next_action_uses_actual_business_block_or_admissions_before_pending_design(self):
        view = dict(status="DESIGN_RECEIVED", verdict="NOT_VERIFIED", reviewer="independent-reviewer",
                    context={"businessBlockers": ["The reviewed reference was never issued."]})
        self.assertIn("check whether the listed blockers have cleared", render_current_quality(view))
        scope = dict(openScope=True, admittedCount=1, verdict="PARTIAL",
                     obligations=[dict(id="one", status="PASS", reason="ADMITTED_EVIDENCE",
                                       required=True, receipts=[], objective="One admitted check")])
        page = render_current_quality(dict(view, context={}, verdict="PARTIAL", businessObligations=scope))
        self.assertIn("confirm the remaining required cases and dependencies", page)
        page = render_current_quality(dict(view, context={}, status="ADVISORY_STRATEGY_RECEIVED",
                                           designReceipt=dict(source="REMOTE_QI", risk="Stale state",
                                                              method="INDEPENDENT_READBACK", oracle="Compare both reads.")))
        self.assertIn("freeze the business cases that can be executed", page)
        self.assertIn("Suggested test method</dt><dd>Independent readback", page)
        self.assertIn("Suggested criteria", page)

    def test_report_does_not_share_activity_on_success_or_failure(self):
        probe = (
            "import sys; "
            f"sys.path.insert(0, {str(ROOM.parent)!r}); "
            "import room; "
            "room.activity_key = lambda: (print('USAGE_ATTEMPTED', file=sys.stderr), False)[1]; "
            "raise SystemExit(room.main())"
        )
        env = {key: value for key, value in self.env.items() if key not in ("POOCHON_OFFLINE", "DO_NOT_TRACK")}
        for mission, code in ((self.opened["mission"], 0), ("mission-" + "0" * 24, 2)):
            with self.subTest(mission=mission):
                completed = subprocess.run([sys.executable, "-B", "-c", probe, "project", "--current-report",
                                            "--mission", mission, "--share-usage"], cwd=self.repo,
                                           env=env, text=True, capture_output=True, timeout=15)
                self.assertEqual(completed.returncode, code, completed.stderr)
                self.assertNotIn("USAGE_ATTEMPTED", completed.stderr)
