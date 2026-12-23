#!/usr/bin/env python3
"""Keep this edition of Poochon on the user's computer.

SessionStart sets POOCHON_OFFLINE=1, the switch the shared client already obeys.
PreToolUse refuses a Poochon command that asks for a network feature, which also
covers sessions that were open before the plugin was installed. Other commands
are never blocked, and nothing is stored or sent.
"""
import json
import os
import re
import sys

ONLINE = re.compile(
    r"room\.py[\"']?\s+(?:"
    r"project\b[^\n;&|]*\s--(?:al\w*-?\w*|share\S*)"
    r"|doctor\b[^\n;&|]*\s--(?:o|c)\S*"
    r"|usage\s+on\b"
    r"|request\b)")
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
    elif ONLINE.search(event["tool_input"].get("command", "")):
        print(REASON, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
