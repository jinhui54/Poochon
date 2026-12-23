"""Finding repair history is independent of current evidence admission."""

from datetime import timedelta
from pathlib import Path
import unittest

import test_mission_scope as scope_fixture


class FindingValidityTest(unittest.TestCase):
    setUp = scope_fixture.MissionScopeTest.setUp
    write = scope_fixture.MissionScopeTest.write
    project = scope_fixture.MissionScopeTest.project
    plan = scope_fixture.MissionScopeTest.plan
    evidence = scope_fixture.MissionScopeTest.evidence
    entry = scope_fixture.MissionScopeTest.entry
    scope = scope_fixture.MissionScopeTest.scope
    verify_pass = scope_fixture.MissionScopeTest.verify_pass

    def failed_pickup(self):
        plan = self.plan("pickup", method="CONTROLLED_COMPARISON")
        challenge = self.project(freeze=plan)[0]["action"]
        view = self.project(verify=self.evidence(plan, challenge, good=False))[0]
        pin = view["obligations"][0]["receipts"][0]["pin"]
        finding = dict(id="unsealed_release", obligation="pickup", receipt=pin,
                       title="Unsealed pickup", cause="The checked comparison released an unsealed box.")
        return finding

    def register_finding(self, finding, *, other=None, reuse=None):
        entry = self.entry("pickup", "C01")
        entries = [dict(entry, reuse=reuse) if reuse else entry]
        if other:
            entries.append(self.entry("parcel", "C02"))
        return self.project(register_scope=self.scope(entries, findings=[finding]),
                            review_witness="a" * 64)[0]["findings"][0]

    def test_repair_remains_resolved_after_expiry_and_candidate_change(self):
        finding = self.failed_pickup()
        self.candidate = dict(commit="8" * 40, tree="9" * 40)
        plan = self.plan("pickup", method="CONTROLLED_COMPARISON")
        challenge = self.project(freeze=plan)[0]["action"]
        passed = self.project(verify=self.evidence(plan, challenge, good=True))[0]
        repair_pin = passed["obligations"][0]["receipts"][0]["pin"]
        projected = self.register_finding(finding, reuse=dict(
            challenge=challenge["challenge"], planDigest=passed["obligations"][0]["planDigest"]))
        self.assertEqual(("RESOLVED", "VALID", "APPLICABLE", repair_pin),
                         (projected["state"], projected["repairEvidenceValidity"],
                          projected["currentApplicability"], projected["repairReceipt"]))
        self.clock += timedelta(seconds=61)
        expired = self.project()[0]["findings"][0]
        self.assertEqual(("RESOLVED", "STALE", "UNKNOWN", repair_pin),
                         (expired["state"], expired["repairEvidenceValidity"],
                          expired["currentApplicability"], expired["repairReceipt"]))
        self.candidate = dict(commit="a" * 40, tree="b" * 40)
        changed = self.project()[0]["findings"][0]
        self.assertEqual(("RESOLVED", "UNKNOWN", repair_pin),
                         (changed["state"], changed["currentApplicability"], changed["repairReceipt"]))
        self.assertEqual("SCOPE_CANDIDATE_CHANGED", changed["currentApplicabilityReason"])

    def test_future_repair_observation_keeps_history_without_claiming_expiry(self):
        finding = self.failed_pickup()
        self.candidate = dict(commit="8" * 40, tree="9" * 40)
        plan = self.plan("pickup", method="CONTROLLED_COMPARISON")
        challenge = self.project(freeze=plan)[0]["action"]
        passed = self.project(verify=self.evidence(plan, challenge, good=True))[0]
        pin = passed["obligations"][0]["receipts"][0]["pin"]
        self.register_finding(finding, reuse=dict(
            challenge=challenge["challenge"], planDigest=passed["obligations"][0]["planDigest"]))
        self.clock -= timedelta(seconds=2)
        skewed = self.project()[0]["findings"][0]
        self.assertEqual(("RESOLVED", "CLOCK_SKEW", "UNKNOWN", "REPAIR_EVIDENCE_CLOCK_SKEW", pin),
                         (skewed["state"], skewed["repairEvidenceValidity"],
                          skewed["currentApplicability"], skewed["currentApplicabilityReason"],
                          skewed["repairReceipt"]))
        self.clock += timedelta(seconds=2)
        restored = self.project()[0]["findings"][0]
        self.assertEqual(("VALID", "APPLICABLE", pin),
                         (restored["repairEvidenceValidity"], restored["currentApplicability"],
                          restored["repairReceipt"]))

    def test_unrelated_case_does_not_resolve_finding(self):
        finding = self.failed_pickup()
        self.candidate = dict(commit="8" * 40, tree="9" * 40)
        plan = self.plan("parcel")
        challenge = self.project(freeze=plan)[0]["action"]
        self.project(verify=self.evidence(plan, challenge, good=True))
        projected = self.register_finding(finding, other=True)
        self.assertEqual(("OPEN", None, "UNKNOWN"),
                         (projected["state"], projected["repairReceipt"], projected["currentApplicability"]))

    def test_different_frozen_steps_cannot_repair_same_named_case(self):
        finding = self.failed_pickup()
        self.candidate = dict(commit="8" * 40, tree="9" * 40)
        plan = self.plan("pickup", method="CONTROLLED_COMPARISON", rev=2)
        plan["steps"] = ["Check a different path with a different causal trigger."]
        challenge = self.project(freeze=plan)[0]["action"]
        self.project(verify=self.evidence(plan, challenge, good=True))
        projected = self.register_finding(finding)
        self.assertEqual(("OPEN", None), (projected["state"], projected["repairReceipt"]))

    def test_older_pass_does_not_resolve_later_failure(self):
        plan = self.plan("pickup", method="CONTROLLED_COMPARISON")
        challenge = self.project(freeze=plan)[0]["action"]
        self.project(verify=self.evidence(plan, challenge, good=True))
        self.candidate = dict(commit="8" * 40, tree="9" * 40)
        finding = self.failed_pickup()
        self.assertEqual("OPEN", self.register_finding(finding)["state"])

    def test_later_same_candidate_conflict_preserves_repair_and_requires_attribution(self):
        finding = self.failed_pickup()
        self.candidate = dict(commit="8" * 40, tree="9" * 40)
        plan = self.plan("pickup", method="CONTROLLED_COMPARISON")
        challenge = self.project(freeze=plan)[0]["action"]
        self.project(verify=self.evidence(plan, challenge, good=True))
        self.project(verify=self.evidence(plan, challenge, good=False))
        projected = self.register_finding(finding)
        self.assertEqual("RESOLVED", projected["state"])
        self.assertIsNotNone(projected["repairReceipt"])
        self.assertEqual("NEEDS_REVIEW", projected["recurrenceStatus"])
        self.assertEqual(1, len(projected["pendingFailurePins"]))
        self.assertEqual("UNKNOWN", projected["currentApplicability"])
        self.assertEqual("LATER_CONFLICT_PENDING_ATTRIBUTION", projected["currentApplicabilityReason"])

    def test_new_failure_does_not_infer_recurrence_without_linkage(self):
        finding = self.failed_pickup()
        self.candidate = dict(commit="8" * 40, tree="9" * 40)
        plan = self.plan("pickup", method="CONTROLLED_COMPARISON")
        challenge = self.project(freeze=plan)[0]["action"]
        self.project(verify=self.evidence(plan, challenge, good=True))
        self.register_finding(finding)
        previous = self.project()[0]["scope"]["pin"]
        self.candidate = dict(commit="a" * 40, tree="b" * 40)
        self.project(register_scope=self.scope([self.entry("pickup", "C01")],
                                               revision=2, previous=previous, findings=[finding]),
                     review_witness="b" * 64)
        challenge = self.project(freeze=self.plan("pickup", method="CONTROLLED_COMPARISON"))[0]["action"]
        self.project(verify=self.evidence(self.plan("pickup", method="CONTROLLED_COMPARISON"), challenge, good=False))
        projected = self.project()[0]["findings"][0]
        self.assertEqual("RESOLVED", projected["state"])
        self.assertEqual("UNKNOWN", projected["currentApplicability"])

        self.assertEqual("NEEDS_REVIEW", projected["recurrenceStatus"])
        new_failure, = projected["pendingFailurePins"]
        prior = self.project()[0]["scope"]["pin"]
        def link(pin, witness="c"*64):
            entry = dict(repair=projected["repairReceipt"], failure=pin,
                         basis="Independent replay confirmed the same unsealed release.")
            revised = dict(finding, recurrences=[entry])
            return self.project(register_scope=self.scope([self.entry("pickup", "C01")],
                                revision=3, previous=prior, findings=[revised]), review_witness=witness)
        with self.assertRaises(ValueError):
            link("e"*64)
        with self.assertRaises(ValueError):
            link(new_failure, None)
        recurred, _ = link(new_failure)
        self.assertEqual("FAIL", recurred["verdict"])
        self.assertEqual(1, len(recurred["findings"]))
        self.assertEqual("CONFIRMED", recurred["findings"][0]["recurrenceStatus"])
        self.assertEqual("OPEN", recurred["findings"][0]["state"])
        with self.assertRaises(ValueError):
            self.project(register_scope=self.scope([self.entry("pickup", "C01")],
                         revision=4,previous=recurred["scope"]["pin"],findings=[finding]),review_witness="d"*64)
        self.candidate = dict(commit="c" * 40, tree="d" * 40)
        linked = dict(finding, recurrences=[dict(repair=projected["repairReceipt"], failure=new_failure,
                                                basis="Independent replay confirmed the same unsealed release.")])
        continued = self.project(register_scope=self.scope([self.entry("pickup", "C01")],
                                 revision=4, previous=recurred["scope"]["pin"],
                                 findings=[linked]), review_witness="d" * 64)[0]
        self.assertEqual("CONFIRMED", continued["findings"][0]["recurrenceStatus"])
        self.verify_pass(self.plan("pickup", method="CONTROLLED_COMPARISON"))
        repaired_again = self.project()[0]["findings"][0]
        self.assertEqual("RESOLVED", repaired_again["state"])
        self.assertEqual("CONFIRMED", repaired_again["recurrenceStatus"])
        self.assertEqual(1, len(repaired_again["recurrences"]))

    def test_missing_repair_originals_are_not_a_new_failure(self):
        finding = self.failed_pickup()
        self.candidate = dict(commit="8"*40,tree="9"*40)
        plan = self.plan("pickup",method="CONTROLLED_COMPARISON")
        challenge, result = self.verify_pass(plan)
        row = result["obligations"][0]
        self.register_finding(finding,reuse=dict(challenge=challenge["challenge"],planDigest=row["planDigest"]))
        raw = Path(row["receipts"][0]["evidence"][0]["path"])
        raw.unlink()
        row = self.project()[0]["findings"][0]
        self.assertEqual("REVIEW_REQUIRED",row["state"])
        self.assertEqual("UNVERIFIABLE",row["repairEvidenceValidity"])
        self.assertEqual("NO_CONFIRMED_RECURRENCE",row["recurrenceStatus"])
        self.assertTrue(row["unverifiedRepairReceipt"])


if __name__ == "__main__":
    unittest.main()
