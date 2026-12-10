import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "preview" / "run_demo.py"
spec = importlib.util.spec_from_file_location("poochon_preview", SCRIPT)
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


class PreviewDemoTest(unittest.TestCase):
    def test_cold_read_rejects_an_unattributed_queue_entry(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "fresh"
            demo.write_demo(out, {"commit": "a" * 40, "tree": "b" * 40})
            saved = out / "repaired" / "after.json"
            data = json.loads(saved.read_text())
            data["manualQueue"].append("UNKNOWN")
            saved.write_text(json.dumps(data))
            status = {row["id"]: row["status"] for row in demo.assess_from_disk(saved.parent)}
            self.assertEqual(status["no_other_effects"], "FAIL")

    def test_observed_baseline_failure_and_one_policy_repair(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "fresh"
            target = {"commit": "a" * 40, "tree": "b" * 40}
            report = demo.write_demo(out, target)
            self.assertEqual(report["assessment"]["baseline"],
                             {"verdict": "FAIL", "failedChecks": ["open_access_to_manual"]})
            self.assertEqual(report["assessment"]["repaired"],
                             {"verdict": "PASS", "failedChecks": []})
            self.assertEqual((out / "baseline" / "contract.json").read_bytes(),
                             (out / "repaired" / "contract.json").read_bytes())
            self.assertEqual((out / "baseline" / "before.json").read_bytes(),
                             (out / "repaired" / "before.json").read_bytes())
            for label in ("baseline", "repaired"):
                case = out / label
                proof = json.loads((case / "proof.json").read_text())
                self.assertEqual(set(proof), {"schema", "caseId", "target", "artifacts"})
                self.assertEqual(set(proof["artifacts"]),
                                 {"contract", "before", "after", "policy", "result"})
                for artifact in proof["artifacts"].values():
                    self.assertEqual(hashlib.sha256((case / artifact["path"]).read_bytes()).hexdigest(),
                                     artifact["sha256"])
                self.assertEqual(demo.assess_from_disk(case),
                                 json.loads((case / "result.json").read_text())["checks"])
            baseline = json.loads((out / "baseline" / "policy.json").read_text())
            repaired = json.loads((out / "repaired" / "policy.json").read_text())
            self.assertEqual({**baseline, "manualReviewTypes": ["BILLING", "ACCESS"]}, repaired)
            with self.assertRaisesRegex(ValueError, "refusing overwrite"):
                demo.write_demo(out, target)

    def test_replay_closed_and_generic_do_not_inflate_state(self):
        before = demo.initial_state()
        policy = {"manualReviewTypes": ["BILLING", "ACCESS"]}
        after = demo.route(before, policy)
        self.assertEqual(after["manualQueue"], ["BILL-OPEN", "ACCESS-OPEN"])
        self.assertEqual(demo.route(after, policy), after)
        self.assertEqual(before["manualQueue"], [])
        self.assertEqual(after["notifications"], [])
        self.assertEqual(after["payments"], [])

    def test_cold_read_catches_wrong_queue(self):
        with tempfile.TemporaryDirectory() as temp:
            case = Path(temp) / "run" / "repaired"
            demo.write_demo(case.parent, {"commit": "a" * 40, "tree": "b" * 40})
            after = json.loads((case / "after.json").read_text())
            after["manualQueue"].remove("ACCESS-OPEN")
            (case / "after.json").write_bytes(demo.encoded(after))
            checks = {item["id"]: item["status"] for item in demo.assess_from_disk(case)}
            self.assertEqual(checks["open_access_to_manual"], "FAIL")


if __name__ == "__main__":
    unittest.main()
