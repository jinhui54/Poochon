"""Focused integrity tests for the offline execution-proof verifier."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from verify_execution import verify  # noqa: E402


COMMIT = "a" * 40
TREE = "b" * 40
CASE = "CASE-01"


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ExecutionProofTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.documents = {
            "contract": {"schema": "poochon.execution-case/v1", "caseId": CASE,
                         "expectedChecks": [{"id": "hard-gate", "hard": True},
                                            {"id": "soft-gate", "hard": False}],
                         "domain": "illustrative"},
            "before": {"observed": "old"},
            "after": {"observed": "new"},
            "policy": {"decision": "recorded"},
            "result": {"schema": "poochon.execution-result/v1", "caseId": CASE,
                       "target": {"commit": COMMIT, "tree": TREE},
                       "checks": [{"id": "hard-gate", "status": "PASS", "reason": "observed"},
                                  {"id": "soft-gate", "status": "PASS", "reason": "observed"}]},
        }
        self.write_proof()

    def write_proof(self):
        artifacts = {}
        for name, document in self.documents.items():
            data = encoded(document)
            (self.root / f"{name}.json").write_bytes(data)
            artifacts[name] = {"path": f"{name}.json", "sha256": digest(data)}
        self.manifest = {"schema": "poochon.execution-proof/v1", "caseId": CASE,
                         "target": {"commit": COMMIT, "tree": TREE}, "artifacts": artifacts}
        self.proof = self.root / "proof.json"
        self.proof.write_bytes(encoded(self.manifest))
        self.anchor = digest(self.proof.read_bytes())

    def check(self, anchor=None, commit=COMMIT, tree=TREE, case=CASE):
        return verify(self.proof, anchor or self.anchor, commit, tree, case)

    def test_valid_case_and_exact_revision(self):
        finding, code = self.check()
        self.assertEqual(code, 0)
        self.assertEqual((finding["proofStatus"], finding["assessmentStatus"]),
                         ("VERIFIED", "PASS"))
        self.assertIn("not verified", finding["note"])
        self.assertEqual(self.check(commit="c" * 40)[1], 2)
        self.assertEqual(self.check(tree="c" * 40)[1], 2)
        self.assertEqual(self.check(case="CASE-02")[1], 2)

    def test_missing_and_modified_artifact(self):
        (self.root / "before.json").unlink()
        self.assertEqual(self.check()[1], 2)
        self.write_proof()
        (self.root / "after.json").write_text('{"observed":"tampered"}')
        self.assertEqual(self.check()[1], 2)

    def test_repin_without_changing_external_anchor_is_invalid(self):
        self.documents["after"]["observed"] = "adversary's observation"
        self.write_proof()
        self.assertEqual(self.check(anchor="0" * 64)[1], 2)
        # A newly trusted external digest would authenticate only file integrity.
        finding, code = self.check()
        self.assertEqual(code, 0)
        self.assertIn("not verified", finding["note"])

    def test_wrong_version_and_unsafe_paths(self):
        self.manifest["schema"] = "poochon.execution-proof/v2"
        self.proof.write_bytes(encoded(self.manifest))
        self.assertEqual(self.check(anchor=digest(self.proof.read_bytes()))[1], 2)
        self.manifest["schema"] = "poochon.execution-proof/v1"
        for path in ("../after.json", "/tmp/after.json"):
            with self.subTest(path=path):
                self.manifest["artifacts"]["after"]["path"] = path
                self.proof.write_bytes(encoded(self.manifest))
                self.assertEqual(self.check(anchor=digest(self.proof.read_bytes()))[1], 2)

    def test_duplicate_keys_symlink_and_duplicate_file(self):
        self.proof.write_bytes(self.proof.read_bytes().replace(b'"caseId":"CASE-01"',
                                                       b'"caseId":"CASE-01","caseId":"CASE-01"', 1))
        self.assertEqual(self.check(anchor=digest(self.proof.read_bytes()))[1], 2)
        self.write_proof()
        (self.root / "linked.json").symlink_to(self.root / "before.json")
        self.manifest["artifacts"]["before"]["path"] = "linked.json"
        self.proof.write_bytes(encoded(self.manifest))
        self.assertEqual(self.check(anchor=digest(self.proof.read_bytes()))[1], 2)
        self.manifest["artifacts"]["before"]["path"] = "after.json"
        self.proof.write_bytes(encoded(self.manifest))
        self.assertEqual(self.check(anchor=digest(self.proof.read_bytes()))[1], 2)

    def test_incomplete_checks_and_hard_failure(self):
        self.documents["result"]["checks"].pop()
        self.write_proof()
        self.assertEqual(self.check()[1], 2)
        self.documents["result"]["checks"] = [
            {"id": "hard-gate", "status": "FAIL", "reason": "failed evidence"},
            {"id": "soft-gate", "status": "BLOCKED", "reason": "waiting"},
        ]
        self.write_proof()
        finding, code = self.check()
        self.assertEqual((code, finding["proofStatus"], finding["assessmentStatus"]),
                         (1, "VERIFIED", "FAIL"))

    def test_nonhard_nonpass_and_forged_editorial_status(self):
        self.documents["result"]["checks"][1]["status"] = "NOT_VERIFIED"
        self.write_proof()
        self.assertEqual(self.check()[0]["assessmentStatus"], "NOT_VERIFIED")
        self.documents["result"]["checks"][1]["status"] = "BLOCKED"
        self.write_proof()
        self.assertEqual(self.check()[0]["assessmentStatus"], "BLOCKED")
        self.documents["result"]["assessmentStatus"] = "PASS"
        self.write_proof()
        self.assertEqual(self.check()[1], 2)

    def test_artifacts_must_be_json_objects(self):
        self.documents["policy"] = ["not an object"]
        self.write_proof()
        self.assertEqual(self.check()[1], 2)

    def test_malformed_bounded_json_returns_invalid(self):
        data = b'{"number":' + b"9" * 5000 + b"}"
        (self.root / "policy.json").write_bytes(data)
        self.manifest["artifacts"]["policy"]["sha256"] = digest(data)
        self.proof.write_bytes(encoded(self.manifest))
        finding, code = self.check(anchor=digest(self.proof.read_bytes()))
        self.assertEqual((finding["proofStatus"], code), ("INVALID", 2))


if __name__ == "__main__":
    unittest.main()
