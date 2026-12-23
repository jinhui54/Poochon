"""Private report export through the real project CLI."""

from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOM = Path(__file__).resolve().parents[1] / "poochon/room.py"
sys.path.insert(0,str(ROOM.parent))
import room


class ReportExportTest(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        self.home = self.root / "home"
        self.repo = self.root / "source-private-account"
        self.export = self.root / "exports"
        for path in (self.home, self.repo, self.export):
            path.mkdir(mode=0o700)
        self.env = dict(PATH="/usr/bin:/bin", HOME=str(self.home),
                        POOCHON_OFFLINE="1", DO_NOT_TRACK="1", CODEX_THREAD_ID="fixture-developer",
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        git = ["git", "-c", "user.name=Fixture", "-c", "user.email=qa@example.invalid",
               "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
        for args in (("init", "-q"), ("commit", "-qm", "Application", "--allow-empty")):
            subprocess.run([*git, *args], cwd=self.repo, env=self.env, check=True, capture_output=True)
        begun = self.cli("--begin", request="Check customer@example.invalid and order ORD-73904.")
        self.mission = begun["mission"]
        self.request = Path(begun["request"])
        self.folder = self.request.parent

    def cli(self, *args, request=None, expected=0):
        result = subprocess.run([sys.executable, "-EsB", str(ROOM), "project", *args],
                                cwd=self.repo, env=self.env, text=True, input=request,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stderr if expected else json.loads(result.stdout)

    def report(self, directory=None, *args, expected=0):
        options = ["--current-report", "--mission", self.mission]
        if directory is not None:
            options += ["--export-report", str(directory), *args]
        return self.cli(*options, expected=expected)

    def test_private_export_is_exact_stable_and_numbered_without_renaming_history(self):
        request = self.request.read_bytes()
        initial = self.report()
        self.assertFalse((self.folder / "report-export-index.json").exists())
        first = self.report(self.export)["currentReport"]
        first_export = first["export"]
        self.assertEqual(first["sha256"], initial["currentReport"]["sha256"])
        self.assertRegex(first_export["filename"], r"^Poochon_\d{8}_\d{6}_001_Project-[a-f0-9]{8}_Acceptance-[a-f0-9]{8}\.html$")
        self.assertTrue(first_export["assignedAtUtc"].endswith("+00:00"))
        self.assertNotIn("private-account", first_export["filename"])
        self.assertNotIn("73904", first_export["filename"])
        self.assertNotIn("customer", first_export["filename"])
        canonical = Path(first["path"]).read_bytes()
        exported = Path(first_export["path"])
        self.assertEqual(canonical, exported.read_bytes())
        self.assertEqual(first["sha256"], sha256(canonical).hexdigest())
        self.assertEqual(stat.S_IMODE(exported.stat().st_mode), 0o600)
        self.assertEqual(self.report(self.export)["currentReport"], first)

        self.cli("--local-review", "--assign", "22222222-2222-4222-8222-222222222222", "--mission", self.mission)
        new = self.report(self.export, "--report-project", "Inventory App",
                          "--report-task", "Save and reload")["currentReport"]
        self.assertEqual(new["export"]["sequence"], 2)
        self.assertTrue(new["export"]["filename"].endswith("_002_Inventory-App_Save-and-reload.html"))
        self.assertNotEqual(new["sha256"], first["sha256"])
        self.assertEqual(Path(first["path"]).read_bytes(), canonical)
        self.assertEqual(exported.read_bytes(), canonical)
        self.assertEqual(self.request.read_bytes(), request)
        self.assertFalse((self.folder / "runs.json").exists())

    def test_requested_private_export_rejects_conflicts_and_leaves_original_untouched(self):
        response = self.report(self.export)["currentReport"]
        original = Path(response["path"])
        other = self.root / "other"
        other.mkdir(mode=0o700)
        collision = other / response["export"]["filename"]
        collision.write_text("Existing user file", encoding="utf-8")
        error = self.report(other, expected=2)
        self.assertIn("REPORT_EXPORT_CONFLICT", error)
        self.assertNotIn("NOT_VERIFIED", error)
        self.assertEqual(collision.read_text(encoding="utf-8"), "Existing user file")
        self.assertEqual(sha256(original.read_bytes()).hexdigest(), response["sha256"])
        self.assertIn("REPORT_EXPORT_LABEL", self.report(other, "--report-task", "foo@example.invalid", expected=2))
        self.assertIn("REPORT_EXPORT_DIRECTORY", self.report(self.repo, expected=2))
        symlink = self.root / "symlink"
        symlink.symlink_to(self.export, target_is_directory=True)
        self.assertIn("REPORT_EXPORT_DIRECTORY", self.report(symlink, expected=2))
        shared = self.root / "shared"
        shared.mkdir(mode=0o755)
        shared.chmod(0o755)
        self.assertIn("REPORT_EXPORT_DIRECTORY", self.report(shared, expected=2))
        worktree = self.root / "sibling"
        subprocess.run(["git", "worktree", "add", "--detach", str(worktree)], cwd=self.repo,
                       env=self.env, capture_output=True, check=True)
        private_in_worktree = worktree / "private"
        private_in_worktree.mkdir(mode=0o700)
        self.assertIn("REPORT_EXPORT_DIRECTORY", self.report(private_in_worktree, expected=2))

    def test_report_options_never_share_usage_even_on_bad_invocation(self):
        for option, value in (("export_report", self.export), ("report_project", ""), ("report_task", "Private")):
            args = SimpleNamespace(begin=True, current_report=False, recover=False, local_review=False,
                                   export_report=None, report_project=None, report_task=None, share_usage=True)
            setattr(args, option, value)
            with self.subTest(option=option), patch.dict(os.environ, {}, clear=True), patch.object(room, "activity_key") as activity:
                room.share_activity(args, {"status": "INPUT_CHANGED"})
                activity.assert_not_called()


if __name__ == "__main__":
    unittest.main()
