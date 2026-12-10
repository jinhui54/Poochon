import unittest, sys, copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from validate_mission import validate,digest,strict_object
class Test(unittest.TestCase):
    def setUp(self):
        self.m={k:'fixture' for k in ('mission_id','owner','outcome','target','scope','non_goals','authority_ref','baseline_ref','spec_ref','applicability_scope')}; self.m.update(assurer='independent',route='production_delivery',requirements=[dict(id='R1',clause='spec',requirement='visible outcome',negative_case='empty',verdict='PASS',evidence_ref='fixture')],gates={f'G{i}':dict(verdict='PASS',evidence_ref='fixture') for i in range(4)})
        for k in ('first_slice_due','candidate_freeze','latest_safe_release','deadline'): self.m[k]='2026-12-01T12:00:00+08:00'
        self.d=digest(self.m); self.m['contract_sha256']=self.d
        self.m['release']=dict(final_sha='a'*40,ci_sha='a'*40,ci_result='PASS',ci_ref='fixture',candidate_review_by='independent',candidate_review_ref='fixture',rollback_ref='fixture',merge_artifact_ref='fixture',deployment_mapping_ref='fixture',production_readback_ref='fixture',production_review_by='independent',production_review_ref='fixture')
    def test_valid(self): self.assertFalse(validate(self.m,3,self.d))
    def test_changed_contract(self): self.m['requirements'][0]['requirement']='weaker'; self.assertTrue(validate(self.m,3,self.d))
    def test_old_ci(self): self.m['release']['ci_sha']='b'*40; self.assertTrue(validate(self.m,2,self.d))
    def test_self_review(self): self.m['assurer']=self.m['owner']; self.assertTrue(validate(self.m,0,self.d))
    def test_skip_gate(self): del self.m['gates']['G1']; self.assertTrue(validate(self.m,3,self.d))
    def test_partial(self): self.m['requirements'][0]['verdict']='PARTIAL'; self.assertTrue(validate(self.m,2,self.d))
    def test_no_production(self): del self.m['release']['production_readback_ref']; self.assertTrue(validate(self.m,3,self.d))
    def test_no_authority(self): self.m['authority_ref']=''; self.assertTrue(validate(self.m,0,self.d))
    def test_empty_requirements(self): self.m['requirements']=[]; self.assertTrue(validate(self.m,0,self.d))
    def test_frozen_contract_detects_context_tampering(self):
        fields = ('mission_id', 'owner', 'assurer', 'outcome', 'target', 'scope',
                  'non_goals', 'authority_ref', 'baseline_ref', 'spec_ref',
                  'applicability_scope', 'candidate_freeze')
        for field in fields:
            with self.subTest(field=field):
                record = copy.deepcopy(self.m)
                record[field] = '2026-12-01T11:59:59+08:00' if field == 'candidate_freeze' else 'changed'
                record['contract_sha256'] = digest(record)
                self.assertIn('frozen contract digest mismatch', validate(record, 2, self.d))

    def test_record_route_mismatch(self):
        self.m['route'] = 'research'
        self.assertIn('checker supports production_delivery only', validate(self.m, 0, digest(self.m)))

    def test_mutable_evidence_is_not_part_of_frozen_digest(self):
        self.m['requirements'][0]['evidence_ref'] = 'new version receipt'
        self.assertEqual(digest(self.m), self.d)

    def test_wrong_evidence_shape(self):
        self.m['release']['ci_ref'] = {'status': 'PASS'}
        self.assertIn('final SHA CI mismatch/missing', validate(self.m, 2, self.d))

    def test_reviewer_normalization(self):
        self.m['assurer'] = self.m['owner'].upper() + ' '
        self.assertIn('independent assurer required', validate(self.m, 0, self.d))

    def test_duplicate_record_key(self):
        with self.assertRaises(ValueError):
            strict_object([('scope', 'original'), ('scope', 'changed')])

    def harness_record(self, independence="REQUIRED"):
        record = copy.deepcopy(self.m)
        record.update(harness_version="1.2", skill_pin_ref="approved project lock",
                      claim_ref="claim ACK", dependency_preflight_ref="actual dependency readbacks",
                      g1_independence=independence,
                      g1_tailoring_reason="Narrow API change, no customer UI" if independence == "RISK_TAILORED" else "")
        slice_ref = "sha256:" + "1" * 64
        record["gates"]["G1"].update(slice_ref=slice_ref, developer_check_ref="developer ran the slice")
        if independence == "REQUIRED":
            record["gates"]["G1"].update(
                independent_review_by="independent", independent_review_verdict="PASS",
                independent_reviewed_slice_ref=slice_ref, independent_review_ref="blind read")
        context = "sha256:" + "2" * 64
        record["release"].update(
            base_sha="b" * 40, final_tree="c" * 40, candidate_context_digest=context,
            integration_evidence_ref="combined impact and configuration",
            combined_self_test_ref="developer combined test",
            candidate_review_verdict="PASS", candidate_reviewed_sha=record["release"]["final_sha"],
            candidate_reviewed_tree="c" * 40, candidate_reviewed_context_digest=context)
        frozen = digest(record)
        record["contract_sha256"] = frozen
        return record, frozen

    def test_harness_combined_valid_and_legacy_still_valid(self):
        record, frozen = self.harness_record()
        self.assertFalse(validate(record, 3, frozen, "1.2"))
        self.assertFalse(validate(self.m, 3, self.d))
        self.assertIn("Harness 1.2 record required", validate(self.m, 3, self.d, "1.2"))

    def test_harness_claim_and_dependency_preflight_required_even_at_g0(self):
        record, frozen = self.harness_record()
        del record["claim_ref"], record["dependency_preflight_ref"]
        self.assertEqual(validate(record, 0, frozen), ["missing claim_ref", "missing dependency_preflight_ref"])

    def test_harness_g1_requires_self_test_and_independent_same_slice_pass(self):
        record, frozen = self.harness_record()
        gate = record["gates"]["G1"]
        for update in ({"independent_review_ref": ""},
                       {"independent_reviewed_slice_ref": "d" * 40},
                       {"independent_review_verdict": "FAIL"},
                       {"independent_review_by": "fixture"}):
            with self.subTest(update=update):
                gate_before = gate.copy()
                gate.update(update)
                self.assertIn("missing independent G1 PASS for this slice", validate(record, 1, frozen))
                gate.update(gate_before)
        gate["developer_check_ref"] = ""
        self.assertIn("missing G1 developer self-test", validate(record, 1, frozen))

    def test_harness_failed_or_blocked_slice_cannot_pass_g2(self):
        for verdict in ("FAIL", "BLOCKED"):
            with self.subTest(verdict=verdict):
                record, frozen = self.harness_record()
                record["gates"]["G1"]["verdict"] = verdict
                self.assertIn("G1 missing PASS/evidence", validate(record, 2, frozen))

    def test_harness_risk_tailoring_keeps_g1_and_requires_frozen_reason(self):
        record, frozen = self.harness_record("RISK_TAILORED")
        self.assertFalse(validate(record, 2, frozen))
        record["g1_tailoring_reason"] = ""
        errors = validate(record, 1, frozen)
        self.assertIn("missing G1 risk tailoring reason", errors)
        self.assertIn("frozen contract digest mismatch", errors)
        del record["gates"]["G1"]
        self.assertIn("G1 missing PASS/evidence", validate(record, 2, frozen))

    def test_harness_pin_and_independent_policy_are_frozen(self):
        for key in ("harness_version", "skill_pin_ref", "g1_independence"):
            with self.subTest(key=key):
                record, frozen = self.harness_record()
                del record[key]
                record["contract_sha256"] = digest(record)
                self.assertIn("frozen contract digest mismatch", validate(record, 0, frozen))

    def test_harness_ci_green_with_no_combined_evidence_fails(self):
        record, frozen = self.harness_record()
        del record["release"]["integration_evidence_ref"], record["release"]["combined_self_test_ref"]
        self.assertIn("missing combined candidate base/tree/context/impact or developer evidence",
                      validate(record, 2, frozen))

    def test_harness_final_tree_context_or_review_drift_fails(self):
        for key, changed in (
            ("candidate_reviewed_sha", "d" * 40), ("candidate_reviewed_tree", "d" * 40),
            ("candidate_reviewed_context_digest", "sha256:" + "d" * 64),
            ("candidate_review_verdict", "NOT_VERIFIED")
        ):
            with self.subTest(key=key):
                record, frozen = self.harness_record()
                record["release"][key] = changed
                self.assertIn("independent review does not match the final combined candidate",
                              validate(record, 2, frozen))

    def test_harness_replan_preserves_the_original_frozen_eta(self):
        record, frozen = self.harness_record()
        record["replan"] = {"old_eta":record["deadline"], "new_eta":"UNKNOWN", "reason":"external evidence pending"}
        self.assertEqual(digest(record), frozen)
        record["deadline"] = "2026-12-01T15:00:00+08:00"
        self.assertIn("frozen contract digest mismatch", validate(record, 0, frozen))

    def ui_record(self, independence="REQUIRED"):
        record, _ = self.harness_record(independence)
        record["ui_impact"] = "UI"
        release = record["release"]
        for stage, ref in (("G2", release["final_sha"]), ("G3", release["production_readback_ref"])):
            record["gates"][stage]["ui_acceptance"] = {
                "functional": {"verdict": "PASS", "evidence_ref": "normal and denied actions", "target_ref": ref},
                "experience": {"verdict": "PASS", "evidence_ref": "complete job as intended user", "target_ref": ref},
            }
        frozen = digest(record)
        record["contract_sha256"] = frozen
        return record, frozen

    def test_ui_requires_both_verdicts_even_when_early_gate_is_tailored(self):
        record, frozen = self.ui_record("RISK_TAILORED")
        self.assertFalse(validate(record, 2, frozen, "1.2", "UI"))
        axes = record["gates"]["G2"]["ui_acceptance"]
        del axes["experience"]
        self.assertIn("G2 UI experience requires PASS evidence for the exact target",
                      validate(record, 2, frozen, "1.2", "UI"))

    def test_ui_experience_pass_does_not_cover_a_functional_failure(self):
        record, frozen = self.ui_record()
        record["gates"]["G2"]["ui_acceptance"]["functional"]["verdict"] = "FAIL"
        self.assertIn("G2 UI functional requires PASS evidence for the exact target",
                      validate(record, 2, frozen))

    def test_ui_acceptance_requires_evidence_and_current_target_per_axis(self):
        for stage, target in (("G2", 2), ("G3", 3)):
            for axis in ("functional", "experience"):
                for key, value in (("target_ref", "stale revision"), ("evidence_ref", ""), ("verdict", "BLOCKED")):
                    with self.subTest(stage=stage, axis=axis, key=key):
                        record, frozen = self.ui_record()
                        record["gates"][stage]["ui_acceptance"][axis][key] = value
                        self.assertIn(f"{stage} UI {axis} requires PASS evidence for the exact target",
                                      validate(record, target, frozen))

    def test_ui_done_requires_production_verdicts_even_when_checking_an_earlier_gate(self):
        for terminal in ("DONE", "DELIVERED"):
            with self.subTest(status=terminal):
                record, frozen = self.ui_record()
                record["status"] = terminal
                self.assertFalse(validate(record, 0, frozen))
                del record["gates"]["G3"]["ui_acceptance"]["experience"]
                self.assertIn("G3 UI experience requires PASS evidence for the exact target",
                              validate(record, 0, frozen))

    def test_ui_impact_is_frozen_and_required_for_new_pins(self):
        record, frozen = self.ui_record()
        record["ui_impact"] = "NO_UI"
        record["contract_sha256"] = digest(record)
        errors = validate(record, 2, frozen, "1.2", "UI")
        self.assertIn("frozen contract digest mismatch", errors)
        self.assertIn("UI impact differs from the required classification", errors)
        old, old_frozen = self.harness_record()
        self.assertFalse(validate(old, 3, old_frozen, "1.2"))
        self.assertIn("UI impact classification required", validate(old, 0, old_frozen, "1.2", "UI"))

    def test_no_ui_release_unaffected_by_ui_acceptance_fields(self):
        record, _ = self.harness_record()
        record["ui_impact"] = "NO_UI"
        frozen = digest(record)
        record["contract_sha256"] = frozen
        self.assertFalse(validate(record, 3, frozen, "1.2", "NO_UI"))

if __name__=='__main__': unittest.main()
