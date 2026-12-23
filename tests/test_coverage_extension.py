"""Synthetic CLI regression for extending a completed quality comparison."""

import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from textwrap import indent
from unittest.mock import patch

import test_recoverable_acceptance as base


DEVELOPER = base.AUTHOR
REVIEWER = base.REVIEWER
OTHER = base.OTHER
REQUIREMENT = (
    "Release a prepared library pickup only to a reader with a badge, during open hours, "
    "and if the sealed parcel is undamaged. The same rules apply at every desk."
)
SOURCE = """\
from pickup_policy import BACKUP_CLOSES, BADGE_REQUIRED_AT_BACKUP


def release_pickup(badge, desk_open, damaged, desk):
    badge_required = desk == "main" or BADGE_REQUIRED_AT_BACKUP
    observes_hours = desk == "main" or BACKUP_CLOSES
    return (badge or not badge_required) and (desk_open or not observes_hours) and not damaged
"""
POLICY = "BACKUP_CLOSES = False\nBADGE_REQUIRED_AT_BACKUP = False\n"

# Each variant changes one obligation; the backup desk intentionally has two defects.
CASES = {
    "badge_required": ((True, True, False), (False, True, False)),
    "parcel_undamaged": ((True, True, False), (True, True, True)),
    "open_hours": ((True, True, False), (True, False, False)),
}
CASE_TEXT = {
    "badge_required": ("the reader presents a badge", "the reader presents no badge"),
    "parcel_undamaged": ("the sealed parcel is undamaged", "the sealed parcel is damaged"),
    "open_hours": ("the pickup desk is open", "the pickup desk is closed"),
}
PARCEL_GAP = "The sealed parcel condition is unverified."
HOURS_GAP = "Opening hours are unverified."
HANDOFF_GAP = "Manual exception handling is unverified."
GAPS = " ".join((PARCEL_GAP, HOURS_GAP, HANDOFF_GAP))
PRIMARY = base.SCRIPT_SETUP + """\
import json

from pickup import release_pickup

challenge = sys.argv[1]
for branch, facts in zip(("control", "variant"), CASES):
    arguments = (*facts, DESK)
    admitted = release_pickup(*arguments)
    print(f"Primary desk journal for {branch}: {arguments!r} -> {admitted!r}")
    print("POOCHON_OBSERVATION " + json.dumps({
        "v": 1, "challenge": challenge, "branch": branch, "values": {FIELD: admitted},
    }))
"""
READBACK = base.SCRIPT_SETUP + """\
import json

from pickup import release_pickup

challenge = sys.argv[1]
for index in (1, 0):
    branch = ("control", "variant")[index]
    badge, desk_open, damaged = CASES[index]
    actual = release_pickup(badge=badge, desk_open=desk_open, damaged=damaged, desk=DESK)
    print(f"Independent pickup query for {branch}: {DESK=} {badge=} {desk_open=} {damaged=} {actual=}")
    print("POOCHON_READBACK " + json.dumps({
        "v": 1, "challenge": challenge, "branch": branch, "values": {FIELD: actual},
    }))
"""
CLOCKED_CLI = """\
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, PRODUCT_PATH)
import room
import session


class FixtureClock(datetime):
    @classmethod
    def now(cls, tz=None):
        current = datetime.now(timezone.utc) + timedelta(seconds=int(os.environ["FIXTURE_CLOCK_OFFSET_SECONDS"]))
        return current.astimezone(tz) if tz else current.replace(tzinfo=None)


session.datetime = FixtureClock
raise SystemExit(room.main())
"""


class CoverageExtensionTest(unittest.TestCase):
    git = base.RecoverableAcceptanceTest.git
    write = base.RecoverableAcceptanceTest.write
    payload = base.RecoverableAcceptanceTest.payload
    cli = base.RecoverableAcceptanceTest.cli
    review = base.RecoverableAcceptanceTest.review

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="poochon-extension-")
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
        self.source = self.repo / "pickup.py"
        self.source.write_text(SOURCE, encoding="utf-8")
        self.policy = self.repo / "pickup_policy.py"
        self.policy.write_text(POLICY, encoding="utf-8")
        self.git("add", self.source.name, self.policy.name)
        self.git(
            "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Library desk policy",
        )
        self.target = {"commit": self.git("rev-parse", "HEAD"), "tree": self.git("rev-parse", "HEAD^{tree}")}
        opened = self.cli(DEVELOPER, "--begin", input_text=REQUIREMENT)
        self.mission = opened["mission"]
        self.assertEqual(opened["candidate"], self.target)
        self.request = Path(opened["request"])
        self.state = self.request.with_name("runs.json")
        self.cli(DEVELOPER, "--local-review", "--assign", REVIEWER, "--mission", self.mission)

    def case(self, field, label, desk="main"):
        setup = f"FIELD = {field!r}\nDESK = {desk!r}\nCASES = {CASES[field]!r}\n"
        probe = self.write(
            f"{label}-probe.py", setup + "import sys\nif '--readback' in sys.argv:\n"
            + indent(READBACK, "    ") + "else:\n" + indent(PRIMARY, "    "),
        )
        scope = {
            "v": 1,
            "target": self.target,
            "script": str(probe),
            "source": {
                "file": self.source.name,
                "sha256": base.sha256(self.source),
                "answer": "The synthetic library pickup entry decides whether the prepared parcel can leave the desk.",
            },
            "oracle": {"control": {field: True}, "variant": {field: False}},
        }
        return scope

    def plan(self, field):
        control, variant = CASE_TEXT[field]
        return {
            "risk": f"A prepared parcel leaves the desk when {variant}.",
            "investigation": "Run the pickup entry in separate primary and independent processes.",
            "control": f"Attempt a pickup when {control}.",
            "variant": f"Attempt a pickup when {variant}.",
            "oracleDesign": "The desk releases the parcel under the control and declines the variant.",
            "next": "Keep obligations without fresh evidence open for later review.",
        }

    def run_probe(self, script, challenge, label, *flags):
        command = [sys.executable, "-EsB", script, challenge, *flags]
        started = base.timestamp()
        run = subprocess.run(command, cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=15)
        finished = base.timestamp()
        self.assertEqual(run.returncode, 0, run.stderr)
        return {
            "command": shlex.join(command), "startedAt": started, "finishedAt": finished, "exitCode": run.returncode,
        }, self.write(f"{label}.stdout", run.stdout)

    def measure(self, scope, challenge, label, *, extension=False):
        script = scope["script"]
        run, raw = self.run_probe(script, challenge, f"{label}-primary")
        readback_run, replay = self.run_probe(script, challenge, f"{label}-readback", "--readback")
        marker = "POOCHON_OBSERVATION "
        raw_lines, replay_lines = raw.read_text().splitlines(), replay.read_text().splitlines()
        values = [json.loads(line.removeprefix(marker)) for line in raw_lines if line.startswith(marker)]
        self.assertEqual(len(values), 2)
        observed = self.payload(f"{label}-observed.json", {
            "v": 1, "challenge": challenge, "observations": {row["branch"]: row["values"] for row in values},
        })
        extracts = {
            branch: [next(line for line in log if line.startswith(prefix + branch + ":"))
                     for log, prefix in ((raw_lines, "Primary desk journal for "),
                                         (replay_lines, "Independent pickup query for "))]
            for branch in ("control", "variant")
        }
        receipt = {
            "v": 1,
            "observations": str(observed),
            "raw": str(raw),
            "review": "The independent reviewer read the separately executed desk journal and pickup query.",
            "gaps": "Only the named synthetic pickup obligation and two branches were checked." if extension else GAPS,
            "execution": {**run, "count": 2, "replay": str(replay), "extracts": extracts},
        }
        if extension:
            receipt["runs"] = {
                role: str(self.payload(f"{label}-{role}-execution.json", {
                    "v": 1, "challenge": challenge, "candidate": self.target["commit"], "tree": self.target["tree"],
                    "scriptSha256": base.sha256(Path(script)), "outputSha256": base.sha256(stdout), **execution,
                }))
                for role, stdout, execution in (
                    ("primary", raw, run), ("readback", replay, readback_run),
                )
            }
        return self.payload(f"{label}-verify.json", receipt)

    def complete_base(self, desk="main", *, label="base", existing_design=None):
        field = "badge_required"
        scope = self.case(field, label, desk)
        design = {"plan": self.plan(field)} if existing_design is None else {"designDigest": existing_design}
        frozen = self.review("--freeze", self.payload(f"{label}-freeze.json", {**scope, **design}))
        self.assertEqual(frozen["status"], "AWAITING_EVIDENCE")
        receipt = self.measure(scope, frozen["challenge"], label)
        result = self.review("--verify", receipt)
        self.assertEqual(result["status"], "INDEPENDENT_COMPARISON")
        self.assertEqual(result["verdict"], "PASS" if desk == "main" else "FAIL")
        return result, receipt

    def cold_read(self):
        result = self.cli(DEVELOPER, "--continue", "--mission", self.mission)
        self.assertEqual((result["dispatch"], result["remote"]), ("NOT_SENT", "NOT_CALLED"))
        return result

    def saved_files(self):
        return {path.relative_to(self.request.parent): path.read_bytes()
                for path in self.request.parent.rglob("*") if path.is_file()}

    def assert_base_unchanged(self, before_run, result, html):
        self.assertEqual(json.loads(self.state.read_bytes())["runs"][0], before_run)
        self.assertEqual(Path(result["report"]).read_bytes(), html)

    def extension_case(self, field, label, gap, desk="main"):
        return {
            **self.case(field, label, desk),
            "plan": self.plan(field),
            "obligation": {"id": field, "label": field.replace("_", " ").capitalize(), "gap": gap},
        }

    def freeze_extension(self, design, label):
        result = self.review("--extend", self.payload(f"{label}-extension.json", design))
        self.assertEqual(result["mission"], self.mission)
        self.assertEqual(result["candidate"], self.target)
        extension = result["coverageExtension"]
        self.assertEqual(extension["status"], "AWAITING_EVIDENCE")
        return extension

    def verify_extension(self, extension, receipt, actor=REVIEWER, expected=0):
        return self.cli(
            actor, "--verify", receipt, "--extension", extension["id"],
            "--request", self.request, "--mission", self.mission, expected=expected,
        )

    def complete_extension(self, field, label, gap, desk="main"):
        design = self.extension_case(field, label, gap, desk)
        extension = self.freeze_extension(design, label)
        receipt = self.measure(design, extension["challenge"], label, extension=True)
        return self.verify_extension(extension, receipt), extension, receipt

    def obligations(self, result):
        rows = result.get("coverage", {}).get("obligations", [])
        by_id = {row["id"]: row["status"] for row in rows}
        self.assertEqual(len(by_id), len(rows), "Repeated evidence must not count the same obligation twice.")
        return by_id

    def test_receipt_timing_diagnostic_preserves_evidence_and_recovery(self):
        import test_reviewer_continuation as native
        self.complete_base()
        design = self.extension_case("open_hours", "hours", HOURS_GAP)
        extra = self.freeze_extension(design, "hours")
        packet = self.measure(design, extra["challenge"], "hours", extension=True)
        saved = self.saved_files()
        for role in ("primary", "readback"):
            with self.subTest(role=role):
                payload = json.loads(packet.read_bytes())
                run = json.loads(Path(payload["runs"][role]).read_bytes())
                run["finishedAt"] = run["startedAt"]
                payload["runs"][role] = str(self.payload(f"{role}-coarse.json", run))
                if role == "primary":
                    payload["execution"]["finishedAt"] = run["finishedAt"]
                short = self.payload(f"{role}-submission.json", payload)
                native.ReviewerContinuationTest.cli(
                    self, REVIEWER, "--verify", short, "--extension", extra["id"],
                    "--request", self.request, "--mission", self.mission, "--host-witness", base.sha256(short),
                    host_actor=REVIEWER, expected=2, diagnostic=role.upper() + "_RUN_TIMES_EQUAL")
                self.assertEqual(saved, self.saved_files())
        result = self.verify_extension(extra, packet)
        self.assertEqual(self.obligations(result)["open_hours"], "PASS")

    def test_scope_and_supplement_share_one_execution_status(self):
        import test_reviewer_continuation as native
        original, _ = self.complete_base()
        prior, _, _ = self.complete_extension("parcel_undamaged", "parcel", PARCEL_GAP)
        design = self.extension_case("open_hours", "hours", HOURS_GAP, desk="backup")
        extra = self.freeze_extension(design, "hours")
        measured = self.measure(design, extra["challenge"], "hours", extension=True)
        current = self.cli(DEVELOPER, "--current-report", "--mission", self.mission)
        self.host = self.write("synthetic-host.py", native.SYNTHETIC_HOST
                              .replace("PRODUCT_PATH", repr(str(base.CLI.parent)))
                              .replace("REPLACEMENT_ID", repr(native.REPLACEMENT)))
        refs = ["request:pickup"]
        item = dict(id="other_desk", case=dict(id="C03", type="API"), objective="Review another pickup desk.",
                    risk="Wrong desk receives the parcel.", sourceRefs=refs, scopeStatus="DEFERRED",
                    reason="The current request covers only the first desk.")
        scope = dict(v=1, target=self.target, request=current["requestSha256"], design=current["obligationDesign"],
                     revision=1, previous=None, reason="Review only the designated desk.", obligations=[item],
                     legacyDisposition=dict(status="REQUIRED", reason="Retain the badge rule.", sourceRefs=refs))
        packet = self.payload("scope.json", scope)
        native.ReviewerContinuationTest.cli(self, REVIEWER, "--register-scope", packet, "--request",
            self.request, "--mission", self.mission, "--host-witness", base.sha256(packet), host_actor=REVIEWER)
        before = self.cold_read()
        self.assertEqual(prior["coverage"], before["coverage"])
        self.assertEqual("PARTIALLY_EXECUTED", before["missionHandoff"]["state"])
        self.assertEqual(before["missionHandoff"]["nextAction"], before["next"])
        self.assert_pending(extra, design)
        failed = self.verify_extension(extra, measured)
        self.assertEqual("FAIL", failed["missionVerdict"])
        self.assertEqual("PASS", failed["legacyComparison"]["status"])
        self.assertEqual("COMPLETED", failed["executionStatus"])
        self.assertEqual(failed["missionHandoff"]["nextAction"], self.cold_read()["next"])
        self.assertNotIn("pendingExtensions", failed)
        page = self.assert_projection(failed, action="Review the failed additional check")
        self.assertNotIn("Additional checks without receipts", page)
        conflict, _, _ = self.complete_extension("open_hours", "backup-correct", HOURS_GAP)
        self.assertEqual("FAIL", conflict["missionVerdict"])
        self.assertEqual("PASS", conflict["legacyComparison"]["status"])
        self.assert_projection(conflict, action="Resolve the conflicting evidence")

    def test_two_supplements_preserve_original_and_remain_cold_readable(self):
        original, _ = self.complete_base()
        original_row = json.loads(self.state.read_bytes())["runs"][0]
        original_html = Path(original["report"]).read_bytes()
        design = self.extension_case("parcel_undamaged", "parcel", PARCEL_GAP)
        open_extension = self.freeze_extension(design, "parcel")

        pending = self.cold_read()
        self.assertEqual(pending["report"], original["report"])
        self.assertEqual(pending["missionVerdict"], original["missionVerdict"])
        self.assertEqual(pending["verdict"], "PASS")
        self.assertNotIn("parcel_undamaged", self.obligations(pending))
        self.assertIn(PARCEL_GAP, Path(pending["report"]).read_text())

        measured = self.measure(design, open_extension["challenge"], "parcel", extension=True)
        # The host already ran both measurements. The product still lacks a receipt.
        self.assert_pending(open_extension, design)
        first = self.verify_extension(open_extension, measured)
        self.assertNotIn("pendingExtensions", first)
        self.assertEqual(self.obligations(first)["parcel_undamaged"], "PASS")
        self.assertNotIn(PARCEL_GAP, first["coverage"]["unresolved"])
        self.assertIn(HOURS_GAP, first["coverage"]["unresolved"])
        self.assertEqual(first["coverage"]["baseReport"], original["report"])
        self.assertEqual(first["coverage"]["baseVerdict"], "PASS")
        self.assertNotEqual(first["report"], original["report"])
        self.assert_projection(first)
        first_html = Path(first["report"]).read_bytes()

        final, second_extension, second_receipt = self.complete_extension("open_hours", "hours", HOURS_GAP)
        self.assertNotEqual(second_extension["challenge"], open_extension["challenge"])
        self.assertEqual(self.obligations(final)["parcel_undamaged"], "PASS")
        self.assertEqual(self.obligations(final)["open_hours"], "PASS")
        self.assertEqual(final["coverage"]["unresolved"].strip(), HANDOFF_GAP)
        self.assertEqual(final["missionVerdict"], "PARTIAL")
        self.assertEqual(final["acceptance"], "OPEN")
        self.assertEqual(len(final["coverage"]["extensions"]), 2)
        self.assertEqual(Path(first["report"]).read_bytes(), first_html)
        self.assert_base_unchanged(original_row, original, original_html)

        final_html = Path(final["report"]).read_bytes()
        stable_state = self.saved_files()
        repeated = self.verify_extension(second_extension, second_receipt)
        self.assertEqual(repeated["report"], final["report"])
        self.assertEqual(repeated["coverage"], final["coverage"])
        cold = self.cold_read()
        self.assertEqual(cold["report"], final["report"])
        self.assertEqual(cold["coverage"], final["coverage"])
        self.assertEqual(Path(cold["report"]).read_bytes(), final_html)
        self.assertEqual(self.saved_files(), stable_state)

        pending_review = self.extension_case("open_hours", "backup-hours", HOURS_GAP, desk="backup")
        unconfirmed = self.freeze_extension(pending_review, "backup-hours")
        self.assert_pending(unconfirmed, pending_review)
        still_current = self.cold_read()
        self.assertEqual(still_current["report"], final["report"])
        self.assertEqual(still_current["coverage"], final["coverage"])

    def assert_pending(self, check, design):
        before = self.state.read_bytes()
        cold = self.cold_read()
        current = self.cli(DEVELOPER, "--current-report", "--mission", self.mission)
        self.assertEqual(cold["pendingExtensions"], current["pendingExtensions"])
        item, = cold["pendingExtensions"]
        self.assertEqual((check["id"], check["challenge"], "UNKNOWN"),
                         (item["id"], item["challenge"], item["hostExecution"]))
        self.assertEqual("PARTIALLY_EXECUTED", cold["executionStatus"])
        self.assertIn("Check existing host runs", cold["next"])
        page = Path(current["currentReport"]["path"]).read_text()
        scope = (current.get("businessObligations") or {}).get("scope") or {}
        cutoff = max(item["frozenAt"], scope.get("registeredAt", ""))
        self.assertIn("Records through " + cutoff, page)
        self.assertIn("Check existing host runs", page)
        self.assertIn(design["obligation"]["label"], page)
        self.assertIn(check["challenge"], page)
        self.assertIn("Copy remaining QA instructions", page)
        self.assertNotIn("Execution complete", page)
        self.assertEqual(before, self.state.read_bytes())

    def check_expired_base_with_no_accepted_addition(self, desk, expected):
        clock = self.write("clocked-cli.py", f"PRODUCT_PATH = {str(base.CLI.parent)!r}\n" + CLOCKED_CLI)
        self.env["FIXTURE_CLOCK_OFFSET_SECONDS"] = "0"
        with patch.object(base, "CLI", clock):
            original, _ = self.complete_base(desk=desk)
            original_bytes = Path(original["report"]).read_bytes()
            for pending in (False, True):
                if pending:
                    self.env["FIXTURE_CLOCK_OFFSET_SECONDS"] = "0"
                    design = self.extension_case("parcel_undamaged", "parcel", PARCEL_GAP)
                    extension = self.freeze_extension(design, "parcel")
                    self.measure(design, extension["challenge"], "parcel", extension=True)
                state = self.state.read_bytes()
                self.env["FIXTURE_CLOCK_OFFSET_SECONDS"] = str(25 * 60 * 60)
                cold = self.cold_read()
                reported = self.cli(DEVELOPER, "--current-report", "--mission", self.mission)
                page = Path(reported["currentReport"]["path"]).read_text()
                for item in (cold, reported):
                    self.assertEqual(("REVIEW_OUTDATED", "NOT_VERIFIED", expected),
                                     (item["status"], item["verdict"], item.get("missionVerdict")))
                    self.assertEqual(bool(item.get("pendingExtensions")), pending)
                    self.assertIn(item["next"], page)
                    self.assertTrue(item["reportHistorical"])
                    self.assertFalse(item.get("checks"))
                self.assertIn("The original independent check failed." if expected == "FAIL" else "Not verified", page)
                if pending:
                    self.assertEqual(cold["executionStatus"], "PARTIALLY_EXECUTED")
                    self.assertIn("Host execution is unknown", cold["next"])
                self.assertEqual(original_bytes, Path(original["report"]).read_bytes())
                self.assertEqual(state, self.state.read_bytes())

    def test_expiry_never_credits_a_pending_first_addition(self):
        self.check_expired_base_with_no_accepted_addition("main", "NOT_VERIFIED")

    def test_expiry_retains_the_same_revision_failure_without_an_admitted_addition(self):
        self.check_expired_base_with_no_accepted_addition("backup", "FAIL")

    def test_aged_base_does_not_hide_a_retained_extension_failure(self):
        clock = self.write("clocked-cli.py", f"PRODUCT_PATH = {str(base.CLI.parent)!r}\n" + CLOCKED_CLI)
        self.env["FIXTURE_CLOCK_OFFSET_SECONDS"] = "0"
        with patch.object(base, "CLI", clock):
            self.complete_base()
            failed, _, _ = self.complete_extension("open_hours", "hours", HOURS_GAP, desk="backup")
            original = Path(failed["report"]).read_bytes()
            state = self.state.read_bytes()
            self.env["FIXTURE_CLOCK_OFFSET_SECONDS"] = str(25 * 60 * 60)
            expired = self.cold_read()
            self.assertEqual(("NOT_VERIFIED", "FAIL"), (expired["verdict"], expired["missionVerdict"]))
            self.assertFalse(expired["coverage"]["baseFresh"])
            self.assertIn("Review the failed additional check", expired["next"])
            page = self.assert_projection(expired, action="Review the failed additional check")
            self.assertIn("Additional check failed", page)
            self.assertIn("Historical", page)
            self.assertEqual(original, Path(expired["report"]).read_bytes())
            self.assertEqual(state, self.state.read_bytes())

    def test_expired_success_stays_stale_when_another_obligation_gets_fresh_evidence(self):
        clock = self.write("clocked-cli.py", f"PRODUCT_PATH = {str(base.CLI.parent)!r}\n" + CLOCKED_CLI)
        self.env["FIXTURE_CLOCK_OFFSET_SECONDS"] = "0"

        def evidence_time():
            offset = timedelta(seconds=int(self.env["FIXTURE_CLOCK_OFFSET_SECONDS"]))
            return (datetime.now(timezone.utc) + offset).isoformat()

        with patch.object(base, "CLI", clock), patch.object(base, "timestamp", side_effect=evidence_time):
            self.complete_base()
            first, _, _ = self.complete_extension("parcel_undamaged", "early-parcel", PARCEL_GAP)
            self.assertEqual(self.obligations(first), {"parcel_undamaged": "PASS"})
            self.assertNotIn(PARCEL_GAP, first["coverage"]["unresolved"])
            historical_report = Path(first["report"])
            historical_bytes = historical_report.read_bytes()
            before_expiry = self.saved_files()

            self.env["FIXTURE_CLOCK_OFFSET_SECONDS"] = str(25 * 60 * 60)
            expired = self.cold_read()
            self.assertEqual(expired["status"], "REVIEW_OUTDATED")
            self.assertEqual(expired["verdict"], "NOT_VERIFIED")
            self.assertTrue(expired["reportHistorical"])
            self.assertEqual(expired["report"], first["report"])
            self.assertEqual(self.obligations(expired), {"parcel_undamaged": "STALE"})
            self.assertIn(PARCEL_GAP, expired["coverage"]["unresolved"])
            self.assertEqual(self.saved_files(), before_expiry)
            self.assertEqual("NOT_VERIFIED", expired["missionVerdict"])
            stale_page = self.assert_projection(expired)
            self.assertNotIn("The checked behavior matched", stale_page)

            fresh, _, _ = self.complete_extension("open_hours", "later-hours", HOURS_GAP)
            self.assertEqual(self.obligations(fresh), {"parcel_undamaged": "STALE", "open_hours": "PASS"})
            self.assertEqual(fresh["coverage"]["unresolved"].strip(), f"{PARCEL_GAP} {HANDOFF_GAP}")
            self.assertEqual([row["fresh"] for row in fresh["coverage"]["extensions"]], [False, True])
            self.assertEqual(fresh["acceptance"], "OPEN")
            self.assertNotEqual(fresh["report"], first["report"])
            self.assertIn("证据过期，待复核", Path(fresh["report"]).read_text())
            self.assertEqual(self.cold_read()["coverage"], fresh["coverage"])
            self.assertEqual("PARTIAL", fresh["missionVerdict"])
            self.assertIn("Open hours", self.assert_projection(fresh))
            self.assertEqual(historical_report.read_bytes(), historical_bytes)

    def test_rejects_unassigned_reviewer_wrong_candidate_stale_source_and_replayed_markers(self):
        original, base_receipt = self.complete_base()
        design = self.extension_case("open_hours", "hours", HOURS_GAP)
        payload = self.payload("proposed-extension.json", design)
        prior = self.saved_files()
        for actor in (DEVELOPER, OTHER):
            with self.subTest(actor=actor):
                self.review("--extend", payload, actor=actor, expected=2)
        wrong = {**design, "target": {**self.target, "commit": "0" * 40}}
        self.review("--extend", self.payload("wrong-candidate.json", wrong), expected=2)
        self.source.write_text(SOURCE + "\n# Tracked source changed.\n", encoding="utf-8")
        self.review("--extend", payload, expected=2)
        self.source.write_text(SOURCE, encoding="utf-8")
        self.assertEqual(self.saved_files(), prior)

        pending = self.freeze_extension(design, "hours")
        before_proof = self.saved_files()
        stale_markers = self.measure(design, original["challenge"], "stale-markers", extension=True)
        self.verify_extension(pending, stale_markers, expected=2)
        raw_base = json.loads(base_receipt.read_bytes())
        raw_stale = json.loads(stale_markers.read_bytes())
        reused = {**raw_base, "runs": raw_stale["runs"]}
        self.verify_extension(pending, self.payload("reused-base-evidence.json", reused), expected=2)

        fresh = self.measure(design, pending["challenge"], "fresh", extension=True)
        self.verify_extension(pending, fresh, actor=OTHER, expected=2)
        run_receipt = json.loads(fresh.read_bytes())
        wrong_output = json.loads(Path(run_receipt["runs"]["primary"]).read_bytes())
        wrong_output["outputSha256"] = "0" * 64
        run_receipt["runs"]["primary"] = str(self.payload("wrong-output-execution.json", wrong_output))
        self.verify_extension(pending, self.payload("wrong-output-verify.json", run_receipt), expected=2)
        self.policy.write_text(POLICY + "\n# Tracked dependency changed.\n", encoding="utf-8")
        self.verify_extension(pending, fresh, expected=2)
        self.git("add", self.policy.name)
        self.git(
            "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Change the library policy source",
        )
        self.verify_extension(pending, fresh, expected=2)
        self.git("checkout", "--quiet", "--detach", self.target["commit"])
        self.policy.write_text(POLICY, encoding="utf-8")
        self.assertEqual(self.saved_files(), before_proof)
        self.assertEqual(self.cold_read()["report"], original["report"])
        self.assertEqual(self.obligations(self.verify_extension(pending, fresh))["open_hours"], "PASS")

    def test_extra_pass_does_not_override_an_active_base_failure(self):
        original, _ = self.complete_base(desk="backup")
        original_row = json.loads(self.state.read_bytes())["runs"][0]
        original_html = Path(original["report"]).read_bytes()
        augmented, _, _ = self.complete_extension("parcel_undamaged", "parcel", PARCEL_GAP)
        self.assertEqual(self.obligations(augmented)["parcel_undamaged"], "PASS")
        self.assertEqual(augmented["coverage"]["baseVerdict"], "FAIL")
        self.assertEqual(augmented["verdict"], "FAIL")
        self.assertEqual(augmented["missionVerdict"], "FAIL")
        self.assertEqual(augmented["coverage"]["baseReport"], original["report"])
        self.assert_base_unchanged(original_row, original, original_html)

    def test_next_candidate_cannot_rebind_a_prior_extension_output_path(self):
        original, _ = self.complete_base()
        previous, _, old_receipt = self.complete_extension("parcel_undamaged", "first-parcel", PARCEL_GAP)
        previous_run = json.loads(self.state.read_bytes())["coverageExtensions"][0]
        historical_reports = {Path(result["report"]): Path(result["report"]).read_bytes()
                              for result in (original, previous)}
        old_output = Path(json.loads(old_receipt.read_bytes())["raw"])
        old_bytes = old_output.read_bytes()

        self.policy.write_text("# Rules for the two library desks.\n" + POLICY, encoding="utf-8")
        self.git("add", self.policy.name)
        self.git(
            "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Document the desk policy",
        )
        self.target = {"commit": self.git("rev-parse", "HEAD"), "tree": self.git("rev-parse", "HEAD^{tree}")}
        moved = self.cli(DEVELOPER, "--current-report", "--mission", self.mission)
        page = Path(moved["currentReport"]["path"]).read_text()
        self.assertIn("Records through " + previous["coverage"]["extensions"][-1]["checkedAt"], page)
        self.assertNotEqual("PASS", moved.get("missionVerdict"))
        self.assertNotIn("coverage", moved)
        self.assertEqual([{"decision": previous_run["decision"], "pin": previous_run["pin"]}],
                         moved["previous"][-1]["additionalChecks"])
        self.assertIn("Historical additional check", page)
        self.assertIn(previous_run["pin"], page)
        successor, _ = self.complete_base(label="second-base", existing_design=original["designDigest"])
        self.assertNotEqual(successor["candidate"], original["candidate"])
        self.assertEqual(successor["candidate"], self.target)
        design = self.extension_case("open_hours", "second-hours", HOURS_GAP)
        pending = self.freeze_extension(design, "second-hours")
        fresh = self.measure(design, pending["challenge"], "second-hours", extension=True)
        fresh_payload = json.loads(fresh.read_bytes())
        fresh_bytes = Path(fresh_payload["raw"]).read_bytes()
        self.assertNotEqual(old_bytes, fresh_bytes)
        before_reuse = self.saved_files()

        # Keep the new challenge, stdout digest and receipts. Only the submitted path is reused.
        old_output.write_bytes(fresh_bytes)
        try:
            rebound = self.payload("rebound-historical-output.json", {**fresh_payload, "raw": str(old_output)})
            self.verify_extension(pending, rebound, expected=2)
        finally:
            old_output.write_bytes(old_bytes)
        self.assertEqual(self.saved_files(), before_reuse)
        self.assertEqual(self.cold_read()["report"], successor["report"])

        accepted = self.verify_extension(pending, fresh)
        self.assertEqual(self.obligations(accepted), {"open_hours": "PASS"})
        self.assertEqual(accepted["coverage"]["baseReport"], successor["report"])
        self.assertEqual(json.loads(self.state.read_bytes())["coverageExtensions"][0], previous_run)
        self.assertEqual(old_output.read_bytes(), old_bytes)
        for path, html in historical_reports.items():
            self.assertEqual(path.read_bytes(), html)

    def assert_projection(self, expected, *, action=None):
        result = self.cli(DEVELOPER, "--current-report", "--mission", self.mission)
        report = Path(result["currentReport"]["path"]).read_text()
        self.assertEqual(result["coverage"], expected["coverage"])
        self.assertIn("Records through " + expected["coverage"]["extensions"][-1]["checkedAt"], report)
        if action:
            self.assertIn(action, report)
            self.assertIn(action, self.cold_read()["next"])
            self.assertNotIn("The original independent check failed.", report)
        return report

    def test_extra_fail_lowers_result_and_disagreement_keeps_one_visible_obligation(self):
        original, _ = self.complete_base()
        self.assertEqual(original["missionVerdict"], "PARTIAL")
        failed, first, _ = self.complete_extension("open_hours", "closed-backup", HOURS_GAP, desk="backup")
        self.assertEqual(self.obligations(failed)["open_hours"], "FAIL")
        self.assertEqual(failed["coverage"]["baseVerdict"], "PASS")
        self.assertEqual(failed["verdict"], "PASS")
        self.assertEqual(failed["missionVerdict"], "FAIL")
        self.assertIn(HOURS_GAP, failed["coverage"]["unresolved"])
        page = self.assert_projection(failed, action="Review the failed additional check")
        self.assertIn("Additional check failed", page)
        self.assertIn("Open hours", page)

        conflict, second, _ = self.complete_extension("open_hours", "closed-main", HOURS_GAP, desk="main")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.obligations(conflict)["open_hours"], "CONFLICT")
        self.assertEqual(conflict["verdict"], "PASS")
        self.assertEqual(conflict["missionVerdict"], "FAIL")
        self.assertIn(HOURS_GAP, conflict["coverage"]["unresolved"])
        self.assertEqual(len(conflict["coverage"]["extensions"]), 2)
        html = Path(conflict["report"]).read_text()
        self.assertIn("open_hours", html)
        self.assertIn("结论冲突", html)
        self.assertEqual(self.cold_read()["coverage"], conflict["coverage"])
        self.assert_projection(conflict, action="Resolve the conflicting evidence")


if __name__ == "__main__":
    unittest.main()
