#!/usr/bin/env python3
"""Record who runs a Poochon review command in Claude Code.

Claude Code passes the session, the subagent and the exact command to this hook
before the command starts. The record stays in the user's private Poochon folder.
Keep only a fingerprint of a literal review invocation, never the command,
working directory or output. It grants no permission and never blocks the user's work.
"""
import hashlib
import json
import shlex
import os
from pathlib import Path
import re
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


REVIEW_TYPES = (REVIEWER, "poochon:" + REVIEWER)
OPERATIONS = {"--register-scope", "--freeze-obligation", "--verify-obligation",
              "--freeze", "--retry-execution", "--extend", "--verify", "--continue-reviewer"}


def review_binding(command, cwd, agent, kind):
    """Allow only documented direct review calls to this installed client."""
    if not command or any(ord(ch) < 32 for ch in command):
        return
    words = shlex.split(command)
    if words[:2] == ["env", "POOCHON_OFFLINE=1"]:
        words = words[2:]
        if words[:3] == ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]:
            words = words[3:]
    if not words or not Path(words[0]).is_absolute():
        return
    executable, args = Path(words[0]), words[1:]
    # A command that merely prints the arguments is not a review.
    if executable.resolve(strict=True) != Path(sys.executable).resolve(strict=True):
        return
    while args and re.fullmatch("-[IBESs]+", args[0]):
        args = args[1:]
    if len(args) < 8 or args[1] != "project":
        return
    client = Path(__file__).resolve(strict=True).parents[3] / "poochon/room.py"
    if not Path(args[0]).is_absolute() or Path(args[0]).resolve(strict=True) != client:
        return
    # Parse a copy. The witness below must bind the original argument order,
    # including the optional receipt flag, exactly as the Runtime sees it.
    options = args[2:]
    compact = "--review-receipt" in options
    if compact:
        if options.count("--review-receipt") != 1 or options.index("--review-receipt") % 2:
            return
        options.remove("--review-receipt")
    pairs = dict(zip(options[::2], options[1::2]))
    operations = OPERATIONS.intersection(pairs)
    if len(pairs) * 2 != len(options) or len(operations) != 1:
        return
    operation, = operations
    if compact and operation not in {"--register-scope", "--freeze-obligation", "--verify-obligation"}:
        return
    if pairs.keys() - {operation, "--request", "--mission", "--host-witness", "--extension", "--candidate-worktree"}:
        return
    if not re.fullmatch("mission-[0-9a-f]{24}", pairs.get("--mission", "")):
        return
    if not re.fullmatch("[0-9a-f]{64}", pairs.get("--host-witness", "")):
        return
    if operation == "--continue-reviewer":
        if agent is not None or "--request" in pairs:
            return
    elif not agent or kind not in REVIEW_TYPES or Path(pairs.get("--request", "")).name != "request.json":
        return
    for flag in (operation, "--request", "--candidate-worktree"):
        if flag in pairs and not Path(pairs[flag]).is_absolute():
            return
    # Same wire format as session.digest. The Runtime recomputes this from
    # the live interpreter, working directory and every argument, including the input pin.
    data = [str(executable.resolve(strict=True)), str(Path(cwd).resolve(strict=True)), args]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def record(event):
    session = event["session_id"]
    agent = event.get("agent_id")
    kind = event.get("agent_type")
    if not IDENTIFIER.fullmatch(session) or agent is not None and not IDENTIFIER.fullmatch(agent):
        return
    now = datetime.now(timezone.utc).isoformat()
    name = event["hook_event_name"]
    if name == "SubagentStart":
        if agent and kind in REVIEW_TYPES:
            write(store(session) / ("agent-" + agent + ".json"),
                  dict(v=1, session=session, agent=agent, agentType=kind, at=now))
        return
    call = event["tool_use_id"]
    if event["tool_name"] != "Bash" or not IDENTIFIER.fullmatch(call):
        return
    if name == "PreToolUse":
        pin = review_binding(event["tool_input"]["command"], event["cwd"], agent, kind)
        if pin:
            write(store(session) / ("call-" + call + ".json"),
                  dict(v=2, session=session, agent=agent, agentType=kind if agent else None,
                       call=call, binding=pin, at=now))
    elif name in ("PostToolUse", "PostToolUseFailure"):
        record_path = Path.home() / ".poochon" / "hosts" / "claude-code" / session / ("call-" + call + ".json")
        if record_path.is_file() and not record_path.is_symlink():
            write(store(session) / ("done-" + call + ".json"), dict(v=1, call=call, at=now))


def main():
    os.umask(0o077)
    try:
        record(json.loads(sys.stdin.buffer.read(4 * 1024 * 1024)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # A missing record leaves the review unverified. Do not interrupt other work.
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
