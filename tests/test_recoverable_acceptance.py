"""Offline regression for reopening a broken test on the same mission and candidate."""

import copy
import hashlib
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


CLI = Path(__file__).resolve().parents[1] / "poochon" / "room.py"
AUTHOR = "fixture-author"
REVIEWER = "22222222-2222-4222-8222-222222222222"
OTHER = "fixture-unassigned"
ORACLE = {"control": {"allowed": True}, "variant": {"allowed": False}}
PLAN = {
    "risk": "An over-capacity request is admitted.",
    "investigation": "Use the committed capacity predicate with two independent measurements.",
    "control": "Submit the exact capacity.",
    "variant": "Submit one unit over capacity.",
    "oracleDesign": "Only the control is allowed.",
    "next": "Keep the original limits and report the checked observations.",
}
SCRIPT_SETUP = """\
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
"""
BROKEN_PROBE = SCRIPT_SETUP + """\
import entry

print("Loaded the committed capacity predicate.", flush=True)
print("Fixture instrumentation stopped before measurement.", file=sys.stderr)
sys.exit(7)
"""
PROBE = SCRIPT_SETUP + """\
import json

from entry import allowed

challenge = sys.argv[1]
for name, units in (("control", 10), ("variant", 11)):
    actual = allowed(units)
    print(f"Primary observed {name}: units={units}, answer={actual}")
    print("POOCHON_OBSERVATION " + json.dumps({
        "v": 1, "challenge": challenge, "branch": name, "values": {"allowed": actual},
    }))
"""
READBACK = SCRIPT_SETUP + """\
import json

from entry import allowed

challenge = sys.argv[1]
for over_capacity, name in ((False, "control"), (True, "variant")):
    units = 10 + over_capacity
    observed = allowed(units)
    print(f"Independent rerun for {name}: input={units}, result={observed}")
    print("POOCHON_READBACK " + json.dumps({
        "v": 1, "challenge": challenge, "branch": name, "values": {"allowed": observed},
    }))
"""


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RecoverableAcceptanceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="poochon-recoverable-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.env = {
            "HOME": str(self.home),
            "PATH": "/usr/bin:/bin",
            "POOCHON_OFFLINE": "1",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_ALLOW_PROTOCOL": "",
        }
        self.git("init", "--quiet")
        self.source = self.repo / "entry.py"
        self.source.write_text(
            "from capacity import LIMIT\n\ndef allowed(units):\n    return units <= LIMIT\n", encoding="utf-8",
        )
        self.dependency = self.repo / "capacity.py"
        self.dependency.write_text("LIMIT = 10\n", encoding="utf-8")
        self.git("add", self.source.name, self.dependency.name)
        self.git(
            "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Fixture predicate",
        )
        self.broken = self.write("broken.py", BROKEN_PROBE)
        self.probe = self.write("primary.py", PROBE)
        self.readback = self.write("readback.py", READBACK)
        opened = self.cli(AUTHOR, "--begin", input_text="Check the capacity boundary.")
        self.mission = opened["mission"]
        self.target = {"commit": self.git("rev-parse", "HEAD"), "tree": self.git("rev-parse", "HEAD^{tree}")}
        self.assertEqual(opened["candidate"], self.target)
        self.request = Path(opened["request"])
        self.state = self.request.with_name("runs.json")
        self.cli(AUTHOR, "--local-review", "--assign", REVIEWER, "--mission", self.mission)
        self.scope = {
            "v": 1, "target": self.target, "script": str(self.broken), "oracle": ORACLE,
            "source": {
                "file": self.source.name, "sha256": sha256(self.source),
                "answer": "The committed predicate owns the synthetic capacity limit.",
            },
        }
        frozen = self.review("--freeze", self.payload("freeze.json", {**self.scope, "plan": PLAN}))
        self.assertEqual(frozen["status"], "AWAITING_EVIDENCE")
        self.challenge = frozen["challenge"]
        self.design = frozen["designDigest"]

    def git(self, *args):
        return subprocess.run(
            ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", *args],
            cwd=self.repo, env=self.env, check=True, capture_output=True, text=True, timeout=15,
        ).stdout.strip()

    def write(self, name, content):
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def payload(self, name, value):
        return self.write(name, json.dumps(value))

    def cli(self, actor, *args, input_text=None, expected=0):
        # Explicit host fixture for workflow tests. The native-gate tests use
        # the unmodified CLI without this fixture as well.
        if "--request" in args:
            import test_reviewer_continuation as native
            value = next(args[i+1] for i, key in enumerate(args)
                         if key in ("--freeze", "--retry-execution", "--verify", "--extend"))
            harness = native.SYNTHETIC_HOST.replace("PRODUCT_PATH", repr(str(Path(__file__).resolve().parents[1] / "poochon")))
            if "FIXTURE_CLOCK_OFFSET_SECONDS" in self.env:
                harness = CLI.read_text().split("raise SystemExit")[0] + harness
            self.host = self.write("fixture-review.py", harness.replace("REPLACEMENT_ID", repr(native.REPLACEMENT)))
            return native.ReviewerContinuationTest.cli(
                self, actor, *args, "--host-witness", sha256(Path(value)), expected=expected, host_actor=actor)
        process = subprocess.run(
            [sys.executable, "-EsB", str(CLI), "project", *map(str, args)],
            cwd=self.repo, env={**self.env, "CODEX_THREAD_ID": actor}, input=input_text,
            text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(process.returncode, expected, process.stdout + process.stderr)
        if expected:
            self.assertFalse(process.stdout)
            self.assertIn("NOT_VERIFIED", process.stderr)
            return None
        return json.loads(process.stdout)

    def review(self, operation, payload, actor=REVIEWER, expected=0):
        return self.cli(
            actor, operation, payload, "--request", self.request, "--mission", self.mission,
            expected=expected,
        )

    def run_probe(self, script, challenge, label):
        command = [sys.executable, "-EsB", str(script), challenge]
        started = timestamp()
        run = subprocess.run(
            command, cwd=self.repo, env=self.env,
            capture_output=True, text=True, timeout=15,
        )
        execution = {
            "command": shlex.join(command), "startedAt": started, "finishedAt": timestamp(),
            "exitCode": run.returncode,
        }
        return execution, self.write(f"{label}.stdout", run.stdout), self.write(f"{label}.stderr", run.stderr)

    def recovery(self):
        execution, out, err = self.run_probe(self.broken, self.challenge, "original")
        self.assertEqual(execution["exitCode"], 7, err.read_text())
        self.assertIn("stopped before measurement", err.read_text())
        receipt = self.payload("failed-execution.json", {
            **execution, "challenge": self.challenge, "candidate": self.target["commit"],
            "tree": self.target["tree"], "scriptSha256": sha256(self.broken),
        })
        return {
            **self.scope, "designDigest": self.design, "script": str(self.probe),
            "recovery": {
                "kind": "INSTRUMENTATION", "review": "The runner stopped before measuring either branch.",
                "execution": str(receipt), "stdout": str(out), "stderr": str(err),
            },
        }

    def completed_measurement(self, challenge, label):
        primary, raw, primary_error = self.run_probe(self.probe, challenge, label + "-primary")
        independent, replay, independent_error = self.run_probe(self.readback, challenge, label + "-readback")
        self.assertEqual(primary["exitCode"], 0, primary_error.read_text())
        self.assertEqual(independent["exitCode"], 0, independent_error.read_text())
        prefix = "POOCHON_OBSERVATION "
        records = [json.loads(line[len(prefix):]) for line in raw.read_text().splitlines() if line.startswith(prefix)]
        observations = self.payload(f"{label}-observed.json", {
            "v": 1, "challenge": challenge, "observations": {r["branch"]: r["values"] for r in records},
        })
        return self.payload(f"{label}-review.json", {
            "v": 1, "observations": str(observations), "raw": str(raw),
            "review": "The separate observations and readback both executed the source predicate.",
            "gaps": "Only the two synthetic capacity observations are covered.",
            "execution": {
                **primary, "count": 2, "replay": str(replay),
                "extracts": {
                    "control": [
                        "Primary observed control: units=10, answer=True",
                        "Independent rerun for control: input=10, result=True",
                    ],
                    "variant": [
                        "Primary observed variant: units=11, answer=False",
                        "Independent rerun for variant: input=11, result=False",
                    ],
                },
            },
        })

    def test_cold_read_before_receipt_checks_existing_attempt_first(self):
        # The host actually started the pinned script. No formal receipt has
        # been submitted yet. The ledger cannot tell this from a fresh freeze.
        before = self.state.read_bytes()
        attempt = self.recovery()
        for command in ("--continue", "--current-report"):
            result = self.cli(AUTHOR, command, "--mission", self.mission)
            self.assertEqual((result["challenge"], result["status"], result["verdict"]),
                             (self.challenge, "AWAITING_EVIDENCE", "NOT_VERIFIED"))
            self.assertEqual(self.state.read_bytes(), before)
            self.assertNotIn("Run the pinned test", result["next"])
            self.assertIn("Check existing host runs", result["next"])
            if command == "--current-report":
                page = Path(result["currentReport"]["path"]).read_text()
                self.assertIn("Check existing host runs", page)
                frozen = json.loads(before)["runs"][-1]["anchor"]["frozenAt"]
                self.assertIn("Records through " + frozen, page)
                self.assertNotIn("Run the frozen tests", page)
        self.assertTrue(Path(attempt["recovery"]["stderr"]).exists())

    def test_reviewer_can_retry_broken_execution_without_changing_oracle(self):
        recovery = self.recovery()
        correct_retry = self.payload("retry.json", recovery)
        initial_state = self.state.read_bytes()
        original = json.loads(initial_state)["runs"][0]

        self.review("--retry-execution", correct_retry, actor=AUTHOR, expected=2)
        self.review("--retry-execution", correct_retry, actor=OTHER, expected=2)
        altered_oracle = {**recovery, "oracle": copy.deepcopy(recovery["oracle"])}
        altered_oracle["oracle"]["variant"]["allowed"] = True
        self.review("--retry-execution", self.payload("changed-oracle.json", altered_oracle), expected=2)
        detached_receipt = json.loads(Path(recovery["recovery"]["execution"]).read_bytes())
        detached_receipt["scriptSha256"] = sha256(self.probe)
        detached = {
            **recovery, "recovery": {
                **recovery["recovery"], "execution": str(self.payload("detached-execution.json", detached_receipt)),
            },
        }
        self.review("--retry-execution", self.payload("detached-retry.json", detached), expected=2)
        clean_dependency = self.dependency.read_bytes()
        self.dependency.write_text("LIMIT = 11\n", encoding="utf-8")
        self.review("--retry-execution", correct_retry, expected=2)
        self.dependency.write_bytes(clean_dependency)
        self.assertEqual(self.state.read_bytes(), initial_state)

        retry = self.review("--retry-execution", correct_retry)
        self.assertEqual(retry["status"], "AWAITING_EVIDENCE")
        self.assertEqual(retry["verdict"], "NOT_VERIFIED")
        self.assertEqual(retry["mission"], self.mission)
        self.assertEqual(retry["candidate"], self.target)
        self.assertEqual(retry["designDigest"], self.design)
        self.assertNotEqual(retry["challenge"], self.challenge)
        self.assertEqual(retry["script"]["sha256"], sha256(self.probe))
        self.assertEqual(
            [(row["challenge"], row["state"]) for row in retry["attempts"]],
            [(self.challenge, "EXECUTION_FAILED"), (retry["challenge"], "AWAITING_EVIDENCE")],
        )
        runs = json.loads(self.state.read_bytes())["runs"]
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0]["anchor"], original["anchor"])
        self.assertNotIn("proof", runs[0])
        self.assertEqual(runs[1]["retryOf"], self.challenge)
        self.assertEqual(runs[1]["anchor"]["retryOf"], self.challenge)
        failed = runs[0]["failure"]
        self.assertEqual((failed["kind"], failed["reviewer"], failed["exitCode"]), ("INSTRUMENTATION", REVIEWER, 7))
        for archived, supplied in (("receipt", "execution"), ("stdout", "stdout"), ("stderr", "stderr")):
            stored = Path(failed[archived]["path"])
            self.assertTrue(stored.is_relative_to(self.request.parent))
            self.assertEqual(stored.read_bytes(), Path(recovery["recovery"][supplied]).read_bytes())
            self.assertEqual(failed[archived]["sha256"], sha256(stored))

        after_retry = self.state.read_bytes()
        stale = self.completed_measurement(self.challenge, "old-challenge")
        self.review("--verify", stale, expected=2)
        self.assertEqual(self.state.read_bytes(), after_retry)

        measured = self.completed_measurement(retry["challenge"], "current-challenge")
        compared = self.review("--verify", measured)
        self.assertEqual(compared["status"], "INDEPENDENT_COMPARISON")
        self.assertEqual(compared["verdict"], "PASS")
        self.assertEqual(compared["missionVerdict"], "PARTIAL")
        self.assertEqual(compared["scope"], "REVIEWED_OBSERVATIONS_ONLY")
        self.assertEqual(compared["acceptance"], "OPEN")
        self.assertEqual(len(compared["checks"]), 2)
        self.assertEqual({check["status"] for check in compared["checks"]}, {"PASS"})
        report = Path(compared["report"]).read_text()
        self.assertIn("INSTRUMENTATION", report)
        self.assertIn(failed["stderr"]["sha256"], report)
        self.assertEqual(compared["attempts"][-1]["state"], "PASS")
        self.assertEqual((compared["dispatch"], compared["remote"]), ("NOT_SENT", "NOT_CALLED"))

        final_state = self.state.read_bytes()
        continued = self.cli(AUTHOR, "--continue", "--mission", self.mission)
        self.assertEqual(continued, compared)
        current_execution = json.loads(measured.read_bytes())["execution"]
        completed_receipt = self.payload("completed-execution.json", {
            **current_execution, "challenge": retry["challenge"], "candidate": self.target["commit"],
            "tree": self.target["tree"], "scriptSha256": sha256(self.probe),
        })
        completed_retry = self.payload("completed-retry.json", {
            **recovery, "recovery": {
                "kind": "EVIDENCE_INSUFFICIENT", "review": "Request additional evidence for the completed comparison.",
                "execution": str(completed_receipt), "stdout": str(self.root / "current-challenge-primary.stdout"),
                "stderr": str(self.root / "current-challenge-primary.stderr"),
            },
        })
        self.review("--retry-execution", completed_retry, expected=2)
        self.assertEqual(self.state.read_bytes(), final_state)

        archived_stderr = Path(failed["stderr"]["path"])
        archived_stderr.write_text("Damaged archive", encoding="utf-8")
        self.cli(AUTHOR, "--continue", "--mission", self.mission, expected=2)
        self.assertEqual(self.state.read_bytes(), final_state)


if __name__ == "__main__":
    unittest.main()
