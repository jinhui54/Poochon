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
