"""Installer coverage using temporary projects and the published previous release."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("install_poochon", ROOT / "install.py")
INSTALLER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INSTALLER)
PREVIOUS = ROOT / "site/preview-3.2/poochon-preview.zip"


class InstallationTest(unittest.TestCase):
    def test_installer_identifies_the_exact_runtime(self):
        runtime = ROOT / "poochon" / "room.py"
        spec = importlib.util.spec_from_file_location("candidate_room", runtime)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(INSTALLER.VERSION, module.BUILD)
        self.assertEqual(set(INSTALLER.FILES), set(module.SKILL_FILES))

    def setUp(self):
        handle = tempfile.TemporaryDirectory()
        self.addCleanup(handle.cleanup)
        self.root = Path(handle.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.project = self.root / "project"
        self.project.mkdir()
        environment = patch.dict(os.environ, {"HOME": str(self.home)})
        environment.start()
        self.addCleanup(environment.stop)
        subprocess.run(["git", "init", "--quiet", "--template=", str(self.project)], check=True)
        self.target = self.project / ".agents/skills/poochon"
        self.evidence = self.home / ".poochon/example-mission"
        self.evidence.parent.mkdir()
        self.evidence.write_text("Prior report", encoding="utf-8")

    def invoke(self, *arguments):
        return subprocess.run([sys.executable, "-ISB", str(ROOT / "install.py"), *arguments],
                              capture_output=True, text=True, check=False)

    def place_previous(self, target):
        target.mkdir(parents=True)
        with zipfile.ZipFile(PREVIOUS) as archive:
            for filename in INSTALLER.PREVIEW_32:
                (target / filename).write_bytes(archive.read(f"poochon/{filename}"))

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_previous_stable_upgrade_checks_receipt_and_preserves_project_history(self):
        self.check_previous_stable("p04.11", INSTALLER.PREVIEW_P04_11)

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_p0413_stable_upgrade_checks_receipt_and_preserves_project_history(self):
        self.check_previous_stable("p04.13", INSTALLER.PREVIEW_P04_13)

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_p0414_stable_upgrade_checks_receipt_and_preserves_project_history(self):
        self.check_previous_stable("p04.14", INSTALLER.PREVIEW_P04_14)

    def test_unpublished_candidate_receipt_stays_distinct_from_stable(self):
        hashes = dict(INSTALLER.PREVIEW_P04_12)
        expected = hashes.pop(INSTALLER.RECEIPT)
        self.assertEqual(set(hashes), set(INSTALLER.FILES))
        self.assertNotEqual(hashes, INSTALLER.content_hashes(INSTALLER.source_files()))
        data = dict(v=1, version="r2.3-preview.3.3-p04.12", files=hashes)
        self.assertEqual(hashlib.sha256((json.dumps(data, sort_keys=True) + "\n").encode()).hexdigest(), expected)

    def test_prior_stable_upgrade_checks_receipt_and_preserves_project_history(self):
        self.check_previous_stable("p04.10", INSTALLER.PREVIEW_P04_10)

    def check_previous_stable(self, version, known):
        folder = ROOT / ("site/preview-3.3-" + version)
        published = json.loads((folder / "poochon-release.json").read_bytes())
        for args, base in ((("--user",), self.home), (("--project", str(self.project)), self.project)):
            with self.subTest(args=args):
                skill = base / ".agents/skills/poochon"
                skill.mkdir(parents=True)
                with zipfile.ZipFile(folder / "poochon-preview.zip") as archive:
                    for name in INSTALLER.FILES:
                        (skill / name).write_bytes(archive.read("poochon/" + name))
                receipt = skill / INSTALLER.RECEIPT
                contents = dict(v=1, version=published["version"], files=published["payload"])
                expected = json.dumps(contents, sort_keys=True) + "\n"
                receipt.write_text(expected)
                self.assertTrue(INSTALLER.matching(skill, known))
                receipt.write_text("{}")
                self.assertEqual(self.invoke(*args, "--upgrade").returncode, 2)
                self.assertEqual(receipt.read_text(), "{}")
                receipt.write_text(expected)
                result = self.invoke(*args, "--upgrade")
                if sys.platform != "darwin":
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Atomic upgrade requires a macOS filesystem", result.stderr)
                    self.assertTrue(INSTALLER.matching(skill, known))
                    self.assertEqual(self.evidence.read_text(), "Prior report")
                    self.assertFalse(list(skill.parent.glob(".poochon-stage-*")))
                    # Remove the preserved fixture before checking the other scope.
                    shutil.rmtree(skill)
                    continue
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(receipt.read_text())["version"], INSTALLER.VERSION)
                self.assertEqual(self.evidence.read_text(), "Prior report")
                self.assertEqual(self.invoke(*args, "--remove").returncode, 0)

    def test_fresh_install_repeat_and_exact_remove(self):
        invocation = ("--project", str(self.project))
        for expected in ("Installed", "Already installed"):
            outcome = self.invoke(*invocation)
            self.assertEqual(outcome.returncode, 0, outcome.stderr)
            self.assertIn(expected, outcome.stdout)
        receipt = json.loads((self.target / INSTALLER.RECEIPT).read_text(encoding="utf-8"))
        self.assertEqual(receipt, {"v": 1, "version": INSTALLER.VERSION,
                                   "files": INSTALLER.content_hashes(INSTALLER.source_files())})
        first = self.invoke(*invocation, "--remove")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.evidence.read_text(encoding="utf-8"), "Prior report")

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_explicit_upgrade_uses_published_project_and_user_files(self):
        for base, invocation in ((self.project, ("--project", str(self.project))),
                                 (self.home, ("--user",))):
            with self.subTest(invocation=invocation):
                target = base / ".agents/skills/poochon"
                self.place_previous(target)
                refused = self.invoke(*invocation)
                self.assertEqual(refused.returncode, 2, refused.stdout)
                self.assertTrue(INSTALLER.matching(target, INSTALLER.PREVIEW_32))
                upgraded = self.invoke(*invocation, "--upgrade")
                self.assertEqual(upgraded.returncode, 0, upgraded.stderr)
                self.assertIn("Upgraded", upgraded.stdout)
                self.assertFalse(list(target.parent.glob(".poochon-stage-*")))
                repeated = self.invoke(*invocation, "--upgrade")
                self.assertEqual(repeated.returncode, 0, repeated.stderr)
                self.assertIn("Already installed", repeated.stdout)
                self.assertEqual(self.invoke(*invocation, "--remove").returncode, 0)
        self.assertEqual(self.evidence.read_text(encoding="utf-8"), "Prior report")

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_upgrade_from_the_exact_preview_33_candidate_keeps_the_mission(self):
        previous = ROOT / 'tests/fixtures/preview-3.3/poochon-install.py'
        invocation = ('--project', str(self.project))
        installed = subprocess.run([sys.executable, '-ISB', str(previous), *invocation],
                                   capture_output=True, text=True, check=True)
        self.assertIn('Installed', installed.stdout)
        self.assertTrue(INSTALLER.matching(self.target, INSTALLER.PREVIEW_33))
        self.assertEqual(self.invoke(*invocation).returncode, 2)
        upgraded = self.invoke(*invocation, '--upgrade')
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)
        self.assertEqual((self.target / 'ASSURANCE.md').read_bytes(), INSTALLER.source_files()['ASSURANCE.md'])
        self.assertEqual(self.invoke(*invocation, '--remove').returncode, 0)
        self.assertEqual(self.evidence.read_text(encoding='utf-8'), 'Prior report')

    def test_upgrade_refuses_customized_files_and_unknown_inventory(self):
        self.place_previous(self.target)
        added = self.target / "my-notes.txt"
        added.write_text("Keep me", encoding="utf-8")
        invocation = ("--project", str(self.project), "--upgrade")
        self.assertEqual(self.invoke(*invocation).returncode, 2)
        self.assertEqual(added.read_text(encoding="utf-8"), "Keep me")
        added.unlink()
        modified = self.target / "SKILL.md"
        modified.write_bytes(b"My modified instructions")
        self.assertEqual(self.invoke(*invocation).returncode, 2)
        self.assertEqual(modified.read_bytes(), b"My modified instructions")

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_exact_p046_upgrade_preserves_history_and_rejects_edits(self):
        self.target.mkdir(parents=True)
        for name in INSTALLER.FILES:
            original = subprocess.check_output(["git", "show", f"67cd726:poochon/{name}"], cwd=ROOT)
            (self.target / name).write_bytes(original)
        receipt = {"v": 1, "version": "r2.3-preview.3.3-p04.6",
                   "files": {name: hashlib.sha256((self.target / name).read_bytes()).hexdigest()
                             for name in INSTALLER.FILES}}
        (self.target / INSTALLER.RECEIPT).write_bytes((json.dumps(receipt, sort_keys=True) + "\n").encode())
        self.assertTrue(INSTALLER.matching(self.target, INSTALLER.PREVIEW_P04_6))
        original = {path.name: path.read_bytes() for path in self.target.iterdir()}
        (self.target / "SKILL.md").write_bytes(b"user edit")
        self.assertEqual(self.invoke("--project", str(self.project), "--upgrade").returncode, 2)
        self.assertEqual((self.target / "SKILL.md").read_bytes(), b"user edit")
        for name, data in original.items():
            (self.target / name).write_bytes(data)
        upgraded = self.invoke("--project", str(self.project), "--upgrade")
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)
        self.assertIn("Restart the coding host", upgraded.stdout)
        self.assertEqual(self.evidence.read_text(), "Prior report")
        self.assertEqual(json.loads((self.target / INSTALLER.RECEIPT).read_text())["version"], INSTALLER.VERSION)

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_exact_p048_upgrade_keeps_reports_and_checks_the_previous_receipt(self):
        self.target.mkdir(parents=True)
        with zipfile.ZipFile(ROOT / "site/preview-3.3-p04.8/poochon-preview.zip") as archive:
            for name in INSTALLER.FILES:
                (self.target / name).write_bytes(archive.read("poochon/" + name))
        receipt = dict(v=1, version="r2.3-preview.3.3-p04.8",
                       files=INSTALLER.content_hashes({name: (self.target / name).read_bytes() for name in INSTALLER.FILES}))
        record = self.target / INSTALLER.RECEIPT
        record.write_text("not a receipt")
        self.assertEqual(self.invoke("--project", str(self.project), "--upgrade").returncode, 2)
        self.assertEqual(record.read_text(), "not a receipt")
        record.write_text(json.dumps(receipt, sort_keys=True) + "\n")
        self.assertTrue(INSTALLER.matching(self.target, INSTALLER.PREVIEW_P04_8))
        self.assertEqual(self.invoke("--project", str(self.project), "--upgrade").returncode, 0)
        self.assertEqual(json.loads(record.read_bytes())["version"], INSTALLER.VERSION)
        self.assertEqual(self.evidence.read_text(), "Prior report")

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_exact_p047_upgrade_preserves_history_and_rejects_edits(self):
        self.target.mkdir(parents=True)
        for name in INSTALLER.FILES:
            original = subprocess.check_output(["git", "show", f"9c2e12cab8bd1ae826710127987653bf44fd64ed:poochon/{name}"], cwd=ROOT)
            (self.target / name).write_bytes(original)
        receipt = {"v": 1, "version": "r2.3-preview.3.3-p04.7",
                   "files": {name: hashlib.sha256((self.target / name).read_bytes()).hexdigest()
                             for name in INSTALLER.FILES}}
        (self.target / INSTALLER.RECEIPT).write_bytes((json.dumps(receipt, sort_keys=True) + "\n").encode())
        self.assertTrue(INSTALLER.matching(self.target, INSTALLER.PREVIEW_P04_7))
        original = {path.name: path.read_bytes() for path in self.target.iterdir()}
        (self.target / "SKILL.md").write_bytes(b"user edit")
        self.assertEqual(self.invoke("--project", str(self.project), "--upgrade").returncode, 2)
        self.assertEqual((self.target / "SKILL.md").read_bytes(), b"user edit")
        for name, data in original.items():
            (self.target / name).write_bytes(data)
        upgraded = self.invoke("--project", str(self.project), "--upgrade")
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)
        self.assertIn("Restart the coding host", upgraded.stdout)
        self.assertEqual(self.evidence.read_text(), "Prior report")
        self.assertEqual(json.loads((self.target / INSTALLER.RECEIPT).read_text())["version"], INSTALLER.VERSION)

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_coverage_upgrade_preserves_old_install_and_refuses_user_files(self):
        target = self.home / ".agents/skills/poochon"
        self.place_previous(target)
        cache = target / "__pycache__"
        cache.mkdir()
        cache_file = cache / "room.cpython-314.pyc"
        cache_file.write_bytes(b"cached bytecode")
        unknown = cache / "user-notes.txt"
        unknown.write_bytes(b"user bytes")
        hashes = INSTALLER.PREVIEW_32
        with patch.object(INSTALLER, "COVERAGE_PREVIEW", hashes), patch.object(INSTALLER, "PREVIEW_32", {}):
            with self.assertRaisesRegex(ValueError, "differs"):
                INSTALLER.install(self.home, user=True, upgrade=True)
            self.assertEqual(unknown.read_bytes(), b"user bytes")
            unknown.unlink()
            with self.assertRaisesRegex(ValueError, "differs"):
                INSTALLER.install(self.home, user=True)
            message = INSTALLER.install(self.home, user=True, upgrade=True)
        backup, = target.parent.parent.glob(".poochon-previous-*")
        self.assertIn(str(backup), message)
        self.assertTrue(INSTALLER.matching(backup, hashes, preserve_python_cache=True))
        self.assertEqual((backup / "__pycache__" / cache_file.name).read_bytes(), b"cached bytecode")
        self.assertFalse(cache.exists())
        self.assertEqual(self.evidence.read_text(encoding="utf-8"), "Prior report")
        self.assertEqual(json.loads((target / INSTALLER.RECEIPT).read_text())["version"], INSTALLER.VERSION)

    def test_exchange_failure_preserves_original_installation(self):
        self.place_previous(self.target)
        with patch.object(INSTALLER, "exchange_directories", side_effect=OSError("exchange failed")):
            with self.assertRaisesRegex(OSError, "exchange failed"):
                INSTALLER.install(self.project, upgrade=True)
        self.assertTrue(INSTALLER.matching(self.target, INSTALLER.PREVIEW_32))
        self.assertFalse(list(self.target.parent.glob(".poochon-stage-*")))

    @unittest.skipUnless(sys.platform == "darwin", "Atomic exchange is supported on macOS")
    def test_concurrent_user_edit_is_restored(self):
        self.place_previous(self.target)
        exchange = INSTALLER.exchange_directories

        def edit_during_exchange(stage, target):
            if not (target / INSTALLER.RECEIPT).exists():
                (target / "SKILL.md").write_bytes(b"Concurrent edit")
            exchange(stage, target)

        with patch.object(INSTALLER, "exchange_directories", side_effect=edit_during_exchange):
            with self.assertRaisesRegex(ValueError, "was restored"):
                INSTALLER.install(self.project, upgrade=True)
        self.assertEqual((self.target / "SKILL.md").read_bytes(), b"Concurrent edit")
        self.assertFalse((self.target / INSTALLER.RECEIPT).exists())
        self.assertFalse(list(self.target.parent.glob(".poochon-stage-*")))


if __name__ == "__main__":
    unittest.main()
