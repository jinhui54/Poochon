"""Harness 2.0 BAC structure checks; fixtures are claims, not business evidence."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_mission import digest, validate
import test_validator

NOW = "2026-12-05T01:00:00+00:00"


def case(cid, gates=("G1", "G2", "G3"), hard=True):
    return {
        "id": cid, "clause": "neutral first buyer", "requirement": "buyer can complete a permitted test purchase",
        "negative_case": "empty order page or unavailable valid quote must not be marked purchased",
        "priority": "P0", "applicable_gates": list(gates), "hard_gate": hard,
        "role": "first buyer", "data_shape": "neutral order with active quote",
        "preconditions": [{"id": "quote", "description": "a valid active quote belongs to this order"}],
        "entry": "ordinary order page", "environment_mode": "SANDBOX", "author": "developer",
        "steps": [
            {"action": "open order page", "expected": "active quote and payable total shown"},
            {"action": "complete sandbox checkout", "expected": "same order has test payment outcome"},
        ],
        "invariants": ["HTTP 200 and a visible button do not establish a purchase"],
        "allowed_evidence": [
            {"gate": "G1", "level": "LOCAL", "mode": "SANDBOX"},
            {"gate": "G2", "level": "LOCAL", "mode": "SANDBOX"},
            {"gate": "G3", "level": "SERVING", "mode": "SANDBOX"},
        ] if "G1" in gates else [
            {"gate": "G3", "level": "SERVING", "mode": "SANDBOX"},
        ],
        "independent_assurer": "independent",
    }


def result(record, gate):
    ref = {"G1": record["gates"]["G1"]["slice_ref"],
           "G2": record["release"]["final_sha"],
           "G3": record["release"]["production_readback_ref"],
           "G4": record["release"]["production_readback_ref"]}[gate]
    level = "SERVING" if gate in ("G3", "G4") else "LOCAL"
    answer = {
        "status": "PASS", "preconditions_met": True, "complete": True,
        "precondition_results": [{"id": "quote", "met": True, "observation": "active quote attached",
                                  "evidence_ref": "sandbox order quote receipt"}],
        "executed_by": "developer", "data_ref": "neutral sandbox order",
        "scope_revision": record["scope_revision"],
        "steps": [
            {"actual_action": "opened order", "observation": "valid quote shown", "expectation_met": True},
            {"actual_action": "paid in sandbox", "observation": "test payment recorded", "expectation_met": True},
        ],
        "evidence": [{"ref": "isolated neutral receipt", "level": level, "mode": "SANDBOX",
                      "version_ref": ref, "role": "first buyer", "environment": "sandbox",
                      "observed_at": NOW}],
        "independent_review_by": "independent", "independent_review_at": NOW,
        "independent_review_verdict": "PASS", "independent_review_ref": "independent comparison",
        "independent_reviewed_version_ref": ref,
    }
    if gate == "G2":
        answer.update(combined_sha=record["release"]["final_sha"],
                      combined_tree=record["release"]["final_tree"],
                      combined_context_digest=record["release"]["candidate_context_digest"])
    if gate in ("G3", "G4"):
        answer["serving_readback_ref"] = ref
    return answer


def fixture():
    legacy = test_validator.Test()
    legacy.setUp()
    record, _ = legacy.harness_record()
    record.update(harness_version="2.0", scope_revision="scope-r1", ui_impact="NO_UI")
    record["requirements"] = [case("BUY-1")]
    record["bac_results"] = {gate: {"BUY-1": result(record, gate)} for gate in ("G1", "G2", "G3")}
    frozen = digest(record)
    record["contract_sha256"] = frozen
    return record, frozen


def closure_fixture():
    record, _ = fixture()
    closure = case("DELIVERY", gates=("G4",))
    closure.update(requirement="buyer received the authorized deliverable", environment_mode="LIVE",
                   steps=[{"action": "open delivered file", "expected": "buyer can read approved revision"}],
                   allowed_evidence=[{"gate": "G4", "level": "LIVE", "mode": "LIVE"}])
    record["requirements"].append(closure)
    record["gates"]["G4"] = {"verdict": "PASS", "evidence_ref": "signed delivery acceptance"}
    outcome = result(record, "G4")
    outcome.update(data_ref="approved delivery", receipt_ref="buyer's delivery receipt",
                   steps=[{"actual_action": "opened delivered file", "observation": "approved revision readable",
                           "expectation_met": True}])
    outcome["evidence"][0].update(ref="observed delivery", level="LIVE", mode="LIVE", environment="production")
    record["bac_results"]["G4"] = {"DELIVERY": outcome}
    frozen = digest(record)
    record["contract_sha256"] = frozen
    return record, frozen


class BACTests(unittest.TestCase):
    def test_d01_first_buyer_structure_pass_is_not_business_acceptance(self):
        record, frozen = fixture()
        self.assertEqual(validate(record, 1, frozen, "2.0", "NO_UI"), [])
        self.assertEqual(validate(record, 3, frozen, "2.0", "NO_UI"), [])

    def test_d02_deleted_case_changed_expectation_or_self_digest_fails(self):
        for edit in ("delete", "expected", "self_digest"):
            with self.subTest(edit=edit):
                record, frozen = fixture()
                if edit == "delete":
                    record["requirements"] = []
                else:
                    record["requirements"][0]["steps"][1]["expected"] = "button appears"
                    if edit == "self_digest":
                        record["contract_sha256"] = digest(record)
                self.assertTrue(validate(record, 0, frozen, "2.0"))

    def test_d03_missing_case_fields_or_duplicate_id_fails(self):
        for field in ("role", "preconditions", "entry", "steps"):
            with self.subTest(field=field):
                record, frozen = fixture()
                record["requirements"][0][field] = [] if field in ("preconditions", "steps") else ""
                self.assertTrue(validate(record, 0, frozen))
        record, frozen = fixture()
        record["requirements"].append(copy.deepcopy(record["requirements"][0]))
        self.assertIn("unique requirement IDs required", validate(record, 0, frozen))

    def test_d04_hard_gate_failed_blocked_not_run_or_no_evidence_fails(self):
        for status in ("FAIL", "BLOCKED", "NOT_RUN"):
            record, frozen = fixture()
            record["bac_results"]["G1"]["BUY-1"]["status"] = status
            self.assertIn("BUY-1/G1: BAC case not PASS", validate(record, 2, frozen))
        record, frozen = fixture()
        record["bac_results"]["G1"]["BUY-1"]["evidence"] = []
        self.assertIn("BUY-1/G1: evidence level/mode/version invalid", validate(record, 1, frozen))

    def test_d05_empty_billing_or_no_quote_cannot_pass(self):
        record, frozen = fixture()
        buyer = record["bac_results"]["G1"]["BUY-1"]
        buyer["status"] = "BLOCKED"
        buyer["preconditions_met"] = False
        buyer["precondition_results"][0].update(met=False, observation="no valid quote")
        buyer["steps"][0]["observation"] = "HTTP 200 empty page; no valid quote"
        buyer["steps"][0]["expectation_met"] = False
        self.assertIn("BUY-1/G1: preconditions not met", validate(record, 1, frozen))
        self.assertIn("BUY-1/G1: actual steps/expectations incomplete", validate(record, 1, frozen))

    def test_d06_outer_menu_only_is_incomplete(self):
        record, frozen = fixture()
        record["bac_results"]["G1"]["BUY-1"]["complete"] = False
        record["bac_results"]["G1"]["BUY-1"]["steps"].pop()
        self.assertIn("BUY-1/G1: incomplete execution", validate(record, 1, frozen))

    def test_d07_mode_level_pair_cannot_be_upgraded(self):
        record, frozen = fixture()
        evidence = record["bac_results"]["G3"]["BUY-1"]["evidence"][0]
        evidence["level"] = "LIVE"
        evidence["mode"] = "LIVE"
        self.assertIn("BUY-1/G3: evidence level/mode/version invalid", validate(record, 3, frozen))

    def test_d08_self_review_or_wrong_combo_fails(self):
        record, frozen = fixture()
        result_ = record["bac_results"]["G2"]["BUY-1"]
        result_["independent_review_by"] = "developer"
        result_["combined_tree"] = "d" * 40
        self.assertIn("BUY-1/G2: independent review invalid", validate(record, 2, frozen))
        self.assertIn("BUY-1/G2: combined candidate mismatch", validate(record, 2, frozen))

    def test_d09_exclusion_requires_frozen_authority_and_hard_gate_cannot_exclude(self):
        record, frozen = fixture()
        record["requirements"][0]["exclusion"] = {"scope": "this mission", "reason": "irrelevant",
            "authority_ref": "approved decision", "scope_revision": "scope-r1"}
        self.assertIn("BUY-1: hard gate cannot be excluded", validate(record, 0, frozen))
        record["requirements"][0]["hard_gate"] = False
        record["requirements"][0]["exclusion"].pop("authority_ref")
        self.assertIn("BUY-1: exclusion requires frozen scope/reason/authority/revision", validate(record, 0, frozen))

    def test_g3_only_case_does_not_block_earlier_gate(self):
        record, _ = fixture()
        record["requirements"].append(case("DEPLOY-ONLY", gates=("G3",)))
        record["bac_results"]["G3"]["DEPLOY-ONLY"] = result(record, "G3")
        frozen = digest(record)
        record["contract_sha256"] = frozen
        self.assertEqual(validate(record, 2, frozen, "2.0"), [])

    def test_old_pin_digest_and_behavior_remain(self):
        legacy = test_validator.Test()
        legacy.setUp()
        record, frozen = legacy.harness_record()
        self.assertEqual(frozen, "2e4ff7eeff4e62e87962b037bfac4bd7bf8266af2d7c1b0a299935383baea43e")
        self.assertEqual(validate(record, 3, frozen, "1.2"), [])
        self.assertIn("Harness 2.0 record required", validate(record, 0, frozen, "2.0"))
        self.assertIn("G4 requires a Harness 2.0 contract with an applicable business case",
                      validate(record, 4, frozen, "1.2"))
        record, frozen = fixture()
        self.assertEqual(frozen, "87820e52d7699e60f4475ff91179d09eaa0c35238630ebe19af6a297b07482ec")
        record["status"] = "DELIVERED"
        self.assertEqual(validate(record, 0, frozen, "2.0"), [])
        self.assertIn("G4 requires a Harness 2.0 contract with an applicable business case",
                      validate(record, 4, frozen, "2.0"))

    def test_g4_pending_allows_g3_in_progress_but_blocks_closure(self):
        record, frozen = closure_fixture()
        del record["bac_results"]["G4"]
        record["status"] = "IN_PROGRESS"
        record["gates"]["G4"]["verdict"] = "NOT_VERIFIED"
        self.assertEqual(validate(record, 3, frozen), [])
        for status in ("DONE", "DELIVERED"):
            with self.subTest(status=status):
                record["status"] = status
                self.assertIn("G4 missing PASS/evidence", validate(record, 0, frozen))
        record["gates"]["G4"]["verdict"] = "PASS"
        self.assertIn("DELIVERY/G4: missing BAC result", validate(record, 3, frozen))

    def test_g4_requires_same_serving_revision_and_a_distinct_business_receipt(self):
        record, frozen = closure_fixture()
        record["status"] = "DONE"
        serving_ref = record["release"]["production_readback_ref"]
        for field, value, error in (
            ("serving_readback_ref", "previous deployment", "serving readback mismatch"),
            ("scope_revision", "previous scope", "scope revision mismatch"),
            ("receipt_ref", "", "distinct business receipt_ref required"),
            ("receipt_ref", serving_ref, "distinct business receipt_ref required"),
            ("independent_review_by", "developer", "independent review invalid"),
            ("independent_reviewed_version_ref", "previous deployment", "independent review invalid"),
            ("independent_review_at", "2025-01-01T00:00:00Z", "review predates its evidence"),
        ):
            with self.subTest(field=field, value=value):
                invalid = copy.deepcopy(record)
                invalid["bac_results"]["G4"]["DELIVERY"][field] = value
                self.assertIn(f"DELIVERY/G4: {error}", validate(invalid, 3, frozen))
        self.assertEqual(validate(record, 0, frozen), [])
        self.assertEqual(validate(record, 4, frozen), [])

    def test_g4_evidence_must_use_the_frozen_mode_and_serving_revision(self):
        record, frozen = closure_fixture()
        for field, bad in (("mode", "SANDBOX"), ("mode", None), ("level", "LOCAL"),
                           ("version_ref", "previous deployment")):
            with self.subTest(field=field, value=bad):
                invalid = copy.deepcopy(record)
                invalid["bac_results"]["G4"]["DELIVERY"]["evidence"][0][field] = bad
                self.assertIn("DELIVERY/G4: evidence level/mode/version invalid",
                              validate(invalid, 4, frozen))
        closure = record["requirements"][-1]
        closure["allowed_evidence"][0]["mode"] = closure["environment_mode"] = "FIXTURE"
        frozen = record["contract_sha256"] = digest(record)
        self.assertIn("DELIVERY: invalid allowed_evidence gate/level/mode", validate(record, 0, frozen))

    def test_excluded_g4_alone_does_not_raise_the_terminal_gate(self):
        record, _ = closure_fixture()
        record["requirements"][-1].update(hard_gate=False, exclusion={
            "scope": "neutral test mission", "reason": "delivery is out of scope",
            "authority_ref": "approved scope", "scope_revision": "scope-r1",
        })
        del record["gates"]["G4"]
        del record["bac_results"]["G4"]
        record["status"] = "DELIVERED"
        frozen = record["contract_sha256"] = digest(record)
        self.assertEqual(validate(record, 0, frozen), [])
        self.assertIn("G4 requires a Harness 2.0 contract with an applicable business case",
                      validate(record, 4, frozen))

    def test_p00_and_non_ui_done_require_g3(self):
        record, _ = fixture()
        record["requirements"][0]["priority"] = "P00"
        record["status"] = "DONE"
        frozen = digest(record)
        record["contract_sha256"] = frozen
        self.assertEqual(validate(record, 0, frozen, "2.0"), [])
        record["bac_results"]["G3"]["BUY-1"]["status"] = "NOT_RUN"
        self.assertIn("BUY-1/G3: BAC case not PASS", validate(record, 0, frozen, "2.0"))

    def test_scope_revision_change_does_not_reuse_old_result(self):
        record, _ = fixture()
        record["scope_revision"] = "scope-r2"
        frozen = digest(record)
        record["contract_sha256"] = frozen
        self.assertIn("BUY-1/G1: scope revision mismatch", validate(record, 1, frozen))

    def test_results_evolve_without_changing_frozen_contract(self):
        record, frozen = fixture()
        record["bac_results"]["G1"]["BUY-1"]["evidence"][0]["ref"] = "new receipt"
        self.assertEqual(digest(record), frozen)

    def test_mixed_evidence_must_all_match_frozen_pair_and_version(self):
        record, frozen = fixture()
        good = record["bac_results"]["G1"]["BUY-1"]["evidence"][0]
        bad = copy.deepcopy(good)
        bad["mode"] = "LIVE"
        record["bac_results"]["G1"]["BUY-1"]["evidence"].append(bad)
        self.assertIn("BUY-1/G1: evidence level/mode/version invalid", validate(record, 1, frozen))
        bad["mode"] = "SANDBOX"
        bad["version_ref"] = "stale"
        self.assertIn("BUY-1/G1: evidence level/mode/version invalid", validate(record, 1, frozen))

    def test_review_assurer_can_have_operated_but_must_not_be_owner(self):
        record, frozen = fixture()
        record["bac_results"]["G1"]["BUY-1"]["executed_by"] = "independent"
        self.assertEqual(validate(record, 1, frozen), [])
        record["requirements"][0]["independent_assurer"] = "fixture"
        self.assertIn("BUY-1: independent assurer required", validate(record, 0, frozen))
        record["requirements"][0]["independent_assurer"] = "developer"
        self.assertIn("BUY-1: independent assurer required", validate(record, 0, frozen))

    def test_risk_tailored_g1_does_not_require_case_independent_receipt(self):
        record, _ = fixture()
        record["g1_independence"] = "RISK_TAILORED"
        record["g1_tailoring_reason"] = "isolated low-risk API fixture"
        result_ = record["bac_results"]["G1"]["BUY-1"]
        for key in ("independent_review_by", "independent_review_at", "independent_review_verdict",
                    "independent_review_ref", "independent_reviewed_version_ref"):
            result_.pop(key)
        frozen = digest(record)
        record["contract_sha256"] = frozen
        self.assertEqual(validate(record, 1, frozen), [])
        self.assertEqual(validate(record, 2, frozen), [])

    def test_declared_authority_expiry_and_exclusion_expiry(self):
        record, _ = fixture()
        record["authority_expires_at"] = "2020-01-01T00:00:00+00:00"
        frozen = digest(record)
        record["contract_sha256"] = frozen
        self.assertIn("mission authority expired or invalid", validate(record, 0, frozen))
        record, _ = fixture()
        record["requirements"][0]["hard_gate"] = False
        record["requirements"][0]["exclusion"] = {"scope": "this mission", "reason": "unrelated",
            "authority_ref": "approved scope", "scope_revision": "scope-r1",
            "authority_expires_at": "2020-01-01T00:00:00+00:00"}
        frozen = digest(record)
        record["contract_sha256"] = frozen
        self.assertIn("BUY-1: exclusion requires frozen scope/reason/authority/revision",
                      validate(record, 0, frozen))

    def test_authorized_nonhard_na_is_bound_to_scope_revision(self):
        record, _ = fixture()
        # The mission still has an independently verified business outcome.
        included = copy.deepcopy(record["requirements"][0])
        included["id"] = "IN-SCOPE"
        record["requirements"].append(included)
        for stage, outcomes in record["bac_results"].items():
            outcomes["IN-SCOPE"] = copy.deepcopy(outcomes["BUY-1"])
        record["requirements"][0]["hard_gate"] = False
        record["requirements"][0]["exclusion"] = {"scope": "neutral test mission", "reason": "not applicable",
            "authority_ref": "approved frozen decision", "scope_revision": "scope-r1",
            "authority_expires_at": "2099-01-01T00:00:00+00:00"}
        for stage in ("G1", "G2", "G3"):
            record["bac_results"][stage]["BUY-1"] = {"status": "N/A", "scope_revision": "scope-r1"}
        frozen = digest(record)
        record["contract_sha256"] = frozen
        self.assertEqual(validate(record, 3, frozen), [])
        record["bac_results"]["G1"]["BUY-1"]["scope_revision"] = "old-scope"
        self.assertIn("BUY-1/G1: scope revision mismatch", validate(record, 1, frozen))

    def test_tailoring_does_not_erase_actual_rejection(self):
        for where in ("gate", "case"):
            record, _ = fixture()
            record.update(g1_independence="RISK_TAILORED", g1_tailoring_reason="limited impact")
            frozen = digest(record)
            record["contract_sha256"] = frozen
            receipt = record["gates"]["G1"] if where == "gate" else record["bac_results"]["G1"]["BUY-1"]
            receipt["independent_review_verdict"] = "FAIL"
            with self.subTest(where=where):
                self.assertTrue(validate(record, 1, frozen))

    def test_review_cannot_approve_later_observation(self):
        record, frozen = fixture()
        record["bac_results"]["G3"]["BUY-1"]["independent_review_at"] = "2025-01-01T00:00:00Z"
        self.assertIn("BUY-1/G3: review predates its evidence", validate(record, 3, frozen))

    def test_production_cannot_close_with_only_a_slice(self):
        record, _ = fixture()
        case = record["requirements"][0]
        case["applicable_gates"] = ["G1"]
        case["allowed_evidence"] = [p for p in case["allowed_evidence"] if p["gate"] == "G1"]
        record.update(status="DELIVERED", contract_sha256=digest(record))
        self.assertIn("G3: no applicable business outcome to verify", validate(record, 0, record["contract_sha256"]))

    def test_sandbox_pair_cannot_claim_a_live_case(self):
        record, _ = fixture()
        record["requirements"][0]["environment_mode"] = "LIVE"
        record["contract_sha256"] = digest(record)
        self.assertIn("BUY-1: final evidence mode differs from the case outcome", validate(record, 0, record["contract_sha256"]))

    def test_explicit_rejection_on_current_non_ui_target_blocks_closure(self):
        record, frozen = fixture()
        record["gates"]["G3"]["ui_acceptance"] = {"experience": {
            "verdict": "FAIL", "target_ref": record["release"]["production_readback_ref"]}}
        self.assertIn("G3: unresolved experience review on the target", validate(record, 3, frozen))

    def test_malformed_types_fail_without_traceback(self):
        for mutation in (
            lambda r: r["requirements"][0].update(preconditions=[{"id": [], "description": "bad"}]),
            lambda r: r["requirements"][0].update(applicable_gates={"G1": True}),
            lambda r: r["requirements"][0].update(allowed_evidence=[{"gate": "G1", "level": [], "mode": []}]),
            lambda r: r["bac_results"]["G1"]["BUY-1"].update(evidence=[{"level": []}]),
        ):
            with self.subTest(mutation=mutation):
                record, frozen = fixture()
                mutation(record)
                self.assertTrue(validate(record, 1, frozen))


if __name__ == "__main__":
    unittest.main()
