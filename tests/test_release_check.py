"""The stable release check is opt-in, bounded, and never downloads executable code."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "poochon"))
import room


TAG = "r2.3-preview.3.3-p04.10"
URL = f"https://github.com/jinhui54/Poochon/releases/download/{TAG}/poochon-release.json"


def fixture(*, draft=False, prerelease=False, channel="stable", url=URL):
    release = {"tag_name": TAG, "draft": draft, "prerelease": prerelease,
               "assets": [{"name": "poochon-release.json", "browser_download_url": url}]}
    manifest = {"v": 1, "version": TAG, "tag": TAG, "channel": channel, "protocol": 1,
                "kit": "poochon-kit.zip", "sha256": "a" * 64,
                "installerSha256": "b" * 64, "archiveSha256": "c" * 64,
                "payload": {name: "d" * 64 for name in room.SKILL_FILES}}
    return release, manifest


class StableReleaseCheckTest(unittest.TestCase):
    def test_stable_manifest_and_exact_redirect_are_read_only(self):
        release, manifest = fixture()
        raw = json.dumps(manifest).encode()
        calls = [
            (200, None, json.dumps(release).encode()),
            (302, "https://release-assets.githubusercontent.com/fixture?signature=opaque", b""),
            (200, None, raw),
        ]
        with patch.object(room, "BUILD", TAG), patch.object(room, "_release_get", side_effect=calls) as fetch:
            result = room.doctor_release()
        self.assertEqual(result["status"], "CURRENT")
        self.assertEqual(result["stableVersion"], TAG)
        self.assertEqual(result["protocol"], 1)
        self.assertEqual(result["manifestSha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["kitSha256"], "a" * 64)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual([call.args[0] for call in fetch.call_args_list],
                         ["api.github.com", "github.com", "release-assets.githubusercontent.com"])

    def test_candidate_never_assumes_published_stable_version(self):
        release, manifest=fixture()
        with patch.object(room, "BUILD", TAG+"-rc.2"), patch.object(room, "_release_get", side_effect=[
            (200, None, json.dumps(release).encode()), (200, None, json.dumps(manifest).encode())]):
            self.assertEqual(room.doctor_release()["status"], "DIFFERENT_STABLE_RELEASE")

    def test_rejects_draft_preview_manifest_mismatch_and_foreign_urls(self):
        scenarios = [
            fixture(draft=True), fixture(prerelease=True), fixture(channel="preview"),
            fixture(url="https://evil.invalid/poochon-release.json"),
        ]
        changed, manifest = fixture()
        manifest["sha256"] = "not-a-digest"
        scenarios.append((changed, manifest))
        changed, manifest = fixture()
        manifest["payload"].pop("room.py")
        scenarios.append((changed, manifest))
        changed, manifest = fixture()
        changed["assets"][0]["digest"] = "sha256:" + "0" * 64
        scenarios.append((changed, manifest))
        for release, manifest in scenarios:
            with self.subTest(release=release, manifest=manifest):
                responses = [(200, None, json.dumps(release).encode()),
                             (200, None, json.dumps(manifest).encode())]
                with patch.object(room, "_release_get", side_effect=responses) as fetch:
                    self.assertEqual(room.doctor_release()["status"], "INVALID_RELEASE")
                    self.assertLessEqual(fetch.call_count, 2)

    def test_rejects_redirect_outside_github_assets(self):
        release, _ = fixture()
        responses = [(200, None, json.dumps(release).encode()),
                     (302, "https://evil.invalid/code", b"")]
        with patch.object(room, "_release_get", side_effect=responses) as fetch:
            self.assertEqual(room.doctor_release()["status"], "INVALID_RELEASE")
            self.assertEqual(fetch.call_count, 2)

    def test_default_and_offline_do_not_fetch(self):
        installation = {"status": "MATCHED_INSTALL_RECEIPT"}
        project = {"projectRoot": True, "committedCandidate": True}
        # Give the managed Codex fixture its own package root. A shared source
        # checkout may also contain Claude adapter files without its plugin manifest.
        with tempfile.TemporaryDirectory() as folder, \
             patch.dict(os.environ, {"CLAUDECODE": "0"}), \
             patch.object(room, "__file__", str(Path(folder) / "poochon" / "room.py")), \
             patch.object(room, "doctor_installation", return_value=installation), \
             patch.object(room, "doctor_project", return_value=project), \
             patch.object(room, "doctor_release") as fetch, \
             patch.object(room, "doctor_remote") as remote:
            self.assertEqual(room.doctor(False)[0]["releaseCheck"]["status"], "UNCHECKED")
            with patch.dict(os.environ, {"POOCHON_OFFLINE": "1"}):
                report, code = room.doctor(False, True)
            self.assertEqual(code, 0)
            self.assertEqual(report["releaseCheck"]["status"], "SUPPRESSED")
            fetch.assert_not_called()
            remote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
