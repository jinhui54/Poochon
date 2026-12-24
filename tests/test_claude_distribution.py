"""The Claude Code plugin build keeps Poochon's client off the network."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / "distribution/claude"
HOOK = ROOT / "listing/hosts/claude/hooks/local_only.py"
ROOM = "/usr/bin/python3 -EsB /plugin/poochon/room.py "


def run(event, **env):
    return subprocess.run([sys.executable, "-ISB", str(HOOK)], input=json.dumps(event).encode(),
                          capture_output=True, env=dict(os.environ, **env))


def bash(command):
    return run(dict(hook_event_name="PreToolUse", tool_name="Bash", tool_input=dict(command=command)))


class LocalOnly(unittest.TestCase):
    def test_session_start_sets_the_offline_switch_once(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "env"
            target.write_text("export KEEP=1\n")
            self.assertEqual(run(dict(hook_event_name="SessionStart"), CLAUDE_ENV_FILE=str(target)).returncode, 0)
            self.assertEqual(target.read_text(), "export KEEP=1\nexport POOCHON_OFFLINE=1\n")

    def test_network_features_are_refused(self):
        for tail in ("project --design --allow-remote --mission m", "project --recover --al --mission m",
                     "project --continue --mission m --share-usage", "doctor --online", "doctor --check-release",
                     "doctor --o", "usage on", "request --packet /a --sha256 b"):
            with self.subTest(tail):
                answer = bash(ROOM + tail)
                self.assertEqual(answer.returncode, 2)
                self.assertIn(b"--local-review", answer.stderr)
        self.assertEqual(bash('python3 "/a b/room.py" doctor --online').returncode, 2)
        for command in ("python3 /a/room.py project \\\n --design --allow-remote --mission m",
                        "R=/a/room.py\npython3 $R project --allow-remote",
                        ROOM + "project --brief 'a;b' --allow-remote",
                        ROOM + "project --brief 'a;b' '--allow-remote'"):
            with self.subTest(command):
                self.assertEqual(bash(command).returncode, 2)

    def test_local_work_and_other_commands_are_untouched(self):
        for command in (ROOM + "doctor", ROOM + "usage off", ROOM + "project --begin --attachment /a",
                        ROOM + "project --local-review --assign t --mission m",
                        ROOM + "library --collection c --share m --approve x",
                        ROOM + "doctor && git log --oneline", ROOM + "doctor && git commit --all",
                        "curl --allow-remote",  "grep -n allow-remote poochon/room.py"):
            with self.subTest(command):
                self.assertEqual(bash(command).returncode, 0)

    def test_listing_keeps_the_source_guidance_and_discloses_reviewer_starts(self):
        # The host README holds the recovery guidance. A build must take it from the source commit.
        self.assertFalse((ROOT / "listing/hosts/claude/README.md").exists())
        self.assertIn('"hosts/claude"', (ROOT / "build.py").read_text())
        for name in ("README.md", "PRIVACY.md"):
            text = (ROOT / "listing" / name).read_text()
            self.assertIn("~/.poochon/hosts/claude-code", text)
            self.assertRegex(text, "(?i)when the poochon reviewer starts")
        self.assertNotIn("$poochon", (ROOT / "listing/poochon/README.md").read_text())

    def test_listing_declares_no_network_host_and_matches_the_marketplace(self):
        plugin = json.loads((ROOT / "listing/.claude-plugin/plugin.json").read_text())
        market = json.loads((ROOT / "marketplace.json").read_text())
        self.assertEqual(plugin["network"], {"hosts": []})
        self.assertIn("./hosts/claude/hooks/local-only.json", plugin["hooks"])
        self.assertEqual([p["name"] for p in market["plugins"]], [plugin["name"]])
        # A "github" source makes `claude plugin update` use SSH and fail for people without a GitHub key.
        live = json.loads((ROOT.parents[1] / ".claude-plugin/marketplace.json").read_text())["plugins"][0]["source"]
        self.assertEqual(live["url"], "https://github.com/jinhui54/Poochon.git")
        self.assertRegex(live["sha"], "^[0-9a-f]{40}$")
        self.assertEqual({k: v for k, v in live.items() if k != "sha"}, market["plugins"][0]["source"])


if __name__ == "__main__":
    unittest.main()
