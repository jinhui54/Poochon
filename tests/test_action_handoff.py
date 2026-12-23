"""The copied handoff is a standalone, evidence-bound task for each role."""
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "poochon"))
from display import _instructions


class _HandoffParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tasks = {}
        self.buttons = {}
        self._task = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "p" and "task" in attrs.get("class", "").split():
            self._task = attrs["id"]
            self.tasks[self._task] = ""
        if tag == "button" and "copy-task" in attrs.get("class", "").split():
            self.buttons[attrs["data-copy-target"]] = attrs

    def handle_endtag(self, tag):
        if tag == "p":
            self._task = None

    def handle_data(self, data):
        if self._task:
            self.tasks[self._task] += data


class ActionHandoffTest(unittest.TestCase):
    def fixture(self):
        candidate = {"commit": "a" * 40, "tree": "b" * 40}
        receipt = {
            "pin": "c" * 64, "revision": 1, "candidate": candidate,
            "evidenceState": "ADMITTED", "decision": "FAIL",
            "review": "A later conflict hid the prior repair record.",
            "checks": [{"name": "repair_retained", "expected": True, "actual": False, "status": "FAIL"}],
            "evidence": [{"path": "/Users/person/private/host/runs/case_a/primary.log", "sha256": "d" * 64}],
        }
        failure = {
            "id": "lifecycle", "case": {"id": "CASE-1"}, "required": True,
            "definition": {"businessTitle": "Retain the repair history", "version": 3, "priority": "P00",
                           "expected": "The repaired record remains visible until independent cause review.",
                           "purpose": "A false recurrence or missing history can mislead release."},
            "scopeRevision": 4, "status": "FAIL", "reason": "ADMITTED_FAILURE",
            "environment": "ISOLATED", "target": candidate, "revision": 1,
            "admittedPins": [receipt["pin"]], "receipts": [receipt],
        }
        waiting = {
            "id": "permission", "case": {"id": "CASE-2"}, "required": True,
            "definition": {"businessTitle": "Read the authorized record", "version": 2, "priority": "P0",
                           "expected": "An independent reader sees the saved result.",
                           "purpose": "A missing readback prevents acceptance."},
            "scopeRevision": 4, "status": "BLOCKED", "reason": "PRODUCTION_AUTHORITY_UNVERIFIED",
            "environment": "PRODUCTION", "target": candidate, "revision": 1,
            "receipts": [], "admittedPins": [],
        }
        resolved = dict(failure, id="old", case={"id": "CASE-3"})
        projection = {"candidate": candidate, "obligations": [failure, waiting, resolved],
                      "findings": [{"caseId": "CASE-1", "id": "history_conflict", "state": "OPEN", "receipt": receipt["pin"]},
                                   {"caseId": "CASE-3", "id": "old_history", "state": "RESOLVED", "receipt": receipt["pin"]}]}
        view = {"mission": "mission-example", "candidate": candidate, "projectRef": {"digest": "e" * 64}}
        return projection, view

    def parse(self, html):
        parser = _HandoffParser()
        parser.feed(html)
        return parser

    def test_repair_owner_comes_from_bound_host_not_free_text(self):
        projection, view = self.fixture()
        for host, label in (("Codex", "Codex"), ("Claude Code", "Claude Code"), ("<host>", "Coding host")):
            html = _instructions(projection, False, dict(view, host=host))
            self.assertIn(label, self.parse(html).tasks["handoff-codex"])
            self.assertNotIn("<host>", html)

    def test_copy_targets_have_standalone_case_evidence_and_safe_boundaries(self):
        projection, view = self.fixture()
        html = _instructions(projection, False, view)
        parsed = self.parse(html)
        self.assertEqual(set(parsed.tasks), set(parsed.buttons))
        self.assertEqual(set(parsed.tasks), {"handoff-codex", "handoff-poochon", "handoff-user"})
        self.assertIn('class="copy-feedback" role="status" aria-live="polite"', html)
        codex = unescape(parsed.tasks["handoff-codex"])
        poochon = unescape(parsed.tasks["handoff-poochon"])
        user = unescape(parsed.tasks["handoff-user"])
        for line in ("mission-example", "Candidate aaaaaaaaaaaa", "CASE-1", "P00", "case version 3",
                     "scope version 4", "history_conflict", "repair_retained: expected True, actual False",
                     "Scope:", "Business impact", "Success criteria", "host/runs/case_a/primary.log",
                     "SHA-256 dddddddddddddddd"):
            self.assertIn(line, codex)
        self.assertIn("CASE-2", poochon)
        self.assertIn("CASE-2", user)
        self.assertNotIn("CASE-2", codex)
        self.assertNotIn("CASE-3", codex)
        self.assertIn("No production actions", codex)
        self.assertIn("No production actions", poochon)
        for body in parsed.tasks.values():
            self.assertNotIn("/Users/", body)
            self.assertNotRegex(body, r"[a-f0-9]{40,}")
        self.assertIn("select the text manually", html)

    def test_stale_failure_does_not_become_code_repair(self):
        projection, view = self.fixture()
        failure = projection["obligations"][0]
        failure["admittedPins"] = []
        failure["reason"] = "EVIDENCE_EXPIRED"
        failure["status"] = "NOT_VERIFIED"
        html = _instructions(projection, True, view)
        parsed = self.parse(html)
        self.assertNotIn("handoff-codex", parsed.tasks)
        self.assertIn("CASE-1", parsed.tasks["handoff-poochon"])
        self.assertIn("尚无可核实的实际偏差", parsed.tasks["handoff-poochon"])
        self.assertIn("不执行生产操作", parsed.tasks["handoff-poochon"])

    def test_old_candidate_receipt_is_not_a_current_code_fix(self):
        projection, view = self.fixture()
        projection["obligations"][0]["target"] = {"commit": "f" * 40, "tree": "b" * 40}
        parsed = self.parse(_instructions(projection, False, view))
        self.assertNotIn("handoff-codex", parsed.tasks)
        self.assertIn("CASE-1", parsed.tasks["handoff-poochon"])


if __name__ == "__main__":
    unittest.main()
