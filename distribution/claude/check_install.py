#!/usr/bin/env python3
"""Install a built plugin over an older one in a throwaway home and check the result.

Uses the real `claude plugin` commands and a git source, because Claude Code runs a
plugin from a local folder in place. It needs no sign-in, calls no model, leaves your
own Claude Code settings alone and exits 1 if a check fails.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SESSION = "11111111-2222-4333-8444-555555555555"
p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--old", required=True, type=Path, help="folder with the installed version, for example 0.9.2")
p.add_argument("--new", required=True, type=Path, help="folder written by build.py")
a = p.parse_args()
failed = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (f": {detail}" if detail and not ok else ""))
    if not ok:
        failed.append(name)


def digests(root, skip=()):
    return {x.relative_to(root).as_posix(): hashlib.sha256(x.read_bytes()).hexdigest()
            for x in sorted(root.rglob("*")) if x.is_file() and x.relative_to(root).parts[0] not in skip}


with tempfile.TemporaryDirectory(prefix="poochon-install-") as folder:
    root = Path(folder).resolve()
    home, project, source, market = (root / name for name in ("home", "project", "source", "market"))
    for path in (home, project, source, market / ".claude-plugin"):
        path.mkdir(parents=True, mode=0o700)
    base = {"HOME": str(home), "PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null", "CLAUDE_CONFIG_DIR": str(home / ".claude")}

    def run(*args, cwd=project, text=None, **env):
        return subprocess.run([str(x) for x in args], cwd=cwd, input=text, env={**base, **env},
                              text=True, capture_output=True, timeout=120)

    def must(*args, **kwargs):
        done = run(*args, **kwargs)
        if done.returncode:
            sys.exit(f"{' '.join(map(str, args[:4]))} failed: {done.stdout}{done.stderr}")
        return done.stdout

    def commit(repo, message):
        must("git", "add", "-A", cwd=repo)
        must("git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "-c", "commit.gpgsign=false", "commit", "-qm", message, cwd=repo)

    def release(build):
        must("git", "rm", "-rq", "--ignore-unmatch", ".", cwd=source)
        for name in digests(build, skip=(".git",)):
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((build / name).read_bytes())
        commit(source, "Build")

    def installed():
        rows = json.loads(must("claude", "plugin", "list", "--json"))
        return Path(next(row["installPath"] for row in rows if row["id"] == "poochon@poochon"))

    def client(*args, text=None):
        return run(sys.executable, "-EsB", installed() / "poochon/room.py", *args, text=text,
                   CLAUDECODE="1", CLAUDE_CODE_SESSION_ID=SESSION, POOCHON_OFFLINE="1")

    def doctor():
        done = client("doctor")
        plugin = json.loads(done.stdout).get("claudePlugin", {}) if done.stdout else {}
        return done.returncode, plugin.get("status")

    for repo in (project, source):
        must("git", "init", "-q", "-b", "claude-plugin", cwd=repo)
    (project / "app.py").write_text("LIMIT = 10\n")
    commit(project, "Project")
    release(a.old)
    (market / ".claude-plugin/marketplace.json").write_text(json.dumps(dict(
        name="poochon", owner=dict(name="Fixture"), plugins=[dict(name="poochon", source=dict(
            source="url", url=source.as_uri(), ref="claude-plugin"))])))
    must("claude", "plugin", "marketplace", "add", market)
    must("claude", "plugin", "install", "poochon@poochon")
    opened = client("project", "--begin", text="Allow at most 10 units.")
    mission = json.loads(opened.stdout)["mission"] if opened.returncode == 0 else sys.exit(opened.stderr)
    records = home / ".poochon"
    before = digests(records)

    release(a.new)
    must("claude", "plugin", "marketplace", "update", "poochon")
    must("claude", "plugin", "update", "poochon@poochon")
    now = installed()
    check("the update installs exactly the new build",
          digests(now, skip=(".in_use", ".orphaned_at")) == digests(a.new, skip=(".git",)), now)
    check("the update leaves review history unchanged", digests(records) == before)
    again = client("project", "--continue", "--mission", mission)
    check("a check started before the update can continue", again.returncode == 0, again.stderr.strip())

    code, status = doctor()
    check("Doctor passes offline with no session open", code == 0, status)
    (now / ".in_use").mkdir(exist_ok=True)
    (now / ".in_use/12345").write_text("{}")
    code, status = doctor()
    check("Doctor passes while Claude Code marks the plugin as in use", code == 0, status)
    (now / ".in_use/12345").unlink()
    (now / ".in_use/extra.py").write_text("pass\n")
    code, status = doctor()
    check("Doctor still reports other added files", code != 0, status)
    (now / ".in_use/extra.py").unlink()
    skill = now / "poochon/SKILL.md"
    original = skill.read_bytes()
    skill.write_bytes(original + b"\n")
    code, status = doctor()
    check("Doctor still reports a changed file", code != 0, status)
    skill.write_bytes(original)

    history = digests(records)
    must("claude", "plugin", "uninstall", "poochon@poochon")
    check("removing the plugin leaves review history unchanged", digests(records) == history)

    release(a.old)
    must("claude", "plugin", "marketplace", "update", "poochon")
    must("claude", "plugin", "install", "poochon@poochon")
    check("going back installs exactly the older build",
          digests(installed(), skip=(".in_use", ".orphaned_at")) == digests(a.old, skip=(".git",)))
    check("going back leaves review history unchanged", digests(records) == history)
print(f"{len(failed)} failed" if failed else "All checks passed")
sys.exit(1 if failed else 0)
