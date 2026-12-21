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
from display import render_current_quality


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
        self.assertIn("<details><summary>原始验收请求</summary>", page)
        self.assertIn("&lt;original&gt;", page)
        self.assertNotIn("<original>", page)
        self.assertIn("完整验收范围待确认", page)
        self.assertIn("整个任务耗时</dt><dd>未知", page)
        self.assertEqual(original, {name: (self.folder / name).read_bytes() for name in original})
        self.assertFalse((self.folder / "runs.json").exists())
        self.assertFalse((self.folder / "active-worktree").exists())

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
        self.assertIn("先请原业务负责人确认并处理下方记录的业务阻断", page)
        self.assertNotIn(view["next"], page)
        for label in ("已观察", "业务阻断", "未执行"):
            self.assertIn(f"<h3>{label}</h3>", page)
        self.assertIn("随附说明，尚未正式接纳", page)
        self.assertIn("有正式接纳证据的义务</dt><dd>0", page)
        self.assertIn("整个任务耗时</dt><dd>未知", page)
        self.assertIn("Historical service took 13.26 seconds.", page)
        self.assertLess(page.index("测试计划</h3>"), page.index("执行证据</h3>"))
        self.assertIn('href="file:///tmp/plan.md"', page)
        self.assertIn(f'href="{view["legacy"]}"', page)

    def test_next_action_uses_actual_business_block_or_admissions_before_pending_design(self):
        view = dict(status="DESIGN_RECEIVED", verdict="NOT_VERIFIED", reviewer="independent-reviewer",
                    context={"businessBlockers": ["The reviewed reference was never issued."]})
        self.assertIn("核对所列业务阻断是否已解除", render_current_quality(view))
        scope = dict(openScope=True, admittedCount=1, verdict="PARTIAL",
                     obligations=[dict(id="one", status="PASS", reason="ADMITTED_EVIDENCE",
                                       required=True, receipts=[], objective="One admitted check")])
        page = render_current_quality(dict(view, context={}, verdict="PARTIAL", businessObligations=scope))
        self.assertIn("确认剩余必验范围及实际依赖", page)
        page = render_current_quality(dict(view, context={}, status="ADVISORY_STRATEGY_RECEIVED",
                                           designReceipt=dict(source="REMOTE_QI", risk="Stale state",
                                                              method="INDEPENDENT_READBACK", oracle="Compare both reads.")))
        self.assertIn("单独冻结可执行的业务义务", page)
        self.assertIn("建议验证方法</dt><dd>独立读回", page)
        self.assertIn("判据建议", page)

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
