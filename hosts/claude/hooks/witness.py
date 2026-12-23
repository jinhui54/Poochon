#!/usr/bin/env python3
"""Record who runs a Poochon review command in Claude Code.

Claude Code passes the session, the subagent and the exact command to this hook
before the command starts. The record stays in the user's private Poochon folder.
For a literal room.py review command it keeps the IDs, the time and a fingerprint of
the interpreter, directory and arguments. It never keeps the command text, a path, the
request or the output. It grants no permission and never blocks the user's work.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
from datetime import datetime, timezone

REVIEWER = "poochon-reviewer"
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,96}")


def private(path):
    path.mkdir(mode=0o700, exist_ok=True)
    state = path.lstat()
    if path.is_symlink() or state.st_uid != os.getuid() or state.st_mode & 0o077:
        raise ValueError("Private host folder required")
    return path


def store(session):
    folder = Path.home()
    for name in (".poochon", "hosts", "claude-code", session):
        folder = private(folder / name)
    return folder


def write(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(name, path)


def fingerprint(command, cwd):
    """The value room.py computes from its own interpreter, directory and arguments."""
    words = shlex.split(command)
    if words[:2] == ["env", "POOCHON_OFFLINE=1"]:
        words = words[2:]
    script = next(i for i, word in enumerate(words) if i and not word.startswith("-"))
    if not os.path.isabs(words[0]) or not os.path.isabs(words[script]):
        raise ValueError("Absolute interpreter and room.py paths required")
    value = [str(Path(words[0]).resolve(strict=True)), str(Path(cwd).resolve(strict=True)), words[script:]]
    return sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def record(event):
    session = event["session_id"]
    agent = event.get("agent_id")
    kind = event.get("agent_type")
    if not IDENTIFIER.fullmatch(session) or agent is not None and not IDENTIFIER.fullmatch(agent):
        return
    now = datetime.now(timezone.utc).isoformat()
    name = event["hook_event_name"]
    if name == "SubagentStart":
        if agent and kind and kind.split(":")[-1] == REVIEWER:
            write(store(session) / ("agent-" + agent + ".json"),
                  dict(v=1, session=session, agent=agent, agentType=kind, at=now))
        return
    call = event["tool_use_id"]
    if event["tool_name"] != "Bash" or not IDENTIFIER.fullmatch(call):
        return
    command = event["tool_input"]["command"]
    if "room.py" not in command or not re.search(r"\s--(?:request|continue-reviewer)\s", command):
        return
    folder = store(session)
    if name == "PreToolUse":
        write(folder / ("call-" + call + ".json"),
              dict(v=2, session=session, agent=agent, agentType=kind, call=call,
                   binding=fingerprint(command, event["cwd"]), at=now))
    else:
        write(folder / ("done-" + call + ".json"), dict(v=1, call=call, at=now))


def main():
    os.umask(0o077)
    try:
        record(json.loads(sys.stdin.buffer.read(4 * 1024 * 1024)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, StopIteration):
        # A missing record leaves the review unverified. Do not interrupt other work.
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
