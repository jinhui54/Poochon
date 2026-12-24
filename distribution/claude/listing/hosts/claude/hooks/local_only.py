#!/usr/bin/env python3
"""Keep this edition of Poochon on the user's computer.

SessionStart sets POOCHON_OFFLINE=1, the switch the shared client already obeys.
PreToolUse refuses a Poochon command that asks for a network feature, which also
covers sessions that were open before the plugin was installed. It is a safeguard,
not a sandbox. Nothing is stored or sent.
"""
import json
import os
import re
import sys


def option(name, shortest):
    """Match an option and every abbreviation of it that argparse accepts."""
    return "--(?:" + "|".join(name[:n] for n in range(len(name), shortest - 1, -1)) + r")(?![\w-])"


ONLINE = re.compile("|".join((
    option("allow-remote", 4), r"\sproject\s.*?" + option("allow-remote", 2), option("share-usage", 6),
    r"\bdoctor\b.*?" + option("online", 1), r"\bdoctor\b.*?" + option("check-release", 1),
    r"\busage\s+[\"']?on\b", r"\brequest\s.*?" + option("packet", 1))), re.DOTALL)


def asks_for_network(command):
    """Read the whole Bash text, so line breaks, variables and quoting do not hide an option."""
    return "room.py" in command and bool(ONLINE.search(command.replace("\\\n", " ")))


REASON = ("Remote QI, usage sharing and online checks are off in this edition of Poochon. "
          "Use --local-review with the poochon-reviewer agent. "
          "To update the plugin, use claude plugin update.")


def main():
    event = json.loads(sys.stdin.buffer.read(4 * 1024 * 1024))
    if event["hook_event_name"] == "SessionStart":
        target = os.environ.get("CLAUDE_ENV_FILE")
        if target:
            with open(target, "a", encoding="utf-8") as stream:
                stream.write("export POOCHON_OFFLINE=1\n")
    elif asks_for_network(event["tool_input"].get("command", "")):
        print(REASON, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
