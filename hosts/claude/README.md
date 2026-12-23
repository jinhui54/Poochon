# Poochon for Claude Code

Development candidate for Claude Code on macOS. It is not part of a published Poochon release yet. Use the [official Codex release](https://github.com/jinhui54/Poochon/releases/latest) until Claude Code support is announced.

The plugin uses the same Runtime files as the Codex client, from the `poochon` folder of this repository. It adds a reviewer agent and a hook that records which Claude Code session or subagent runs a review command.

## Requirements

- macOS and Claude Code 2.1.355 or later, signed in
- `python3` 3.10 or later on your PATH. The macOS system Python is older.
- A trusted local Git project with the change committed

## Install a candidate checkout

```sh
claude plugin marketplace add /absolute/path/to/Poochon
claude plugin install poochon@poochon
```

Start a new session in your project. Call `/poochon:poochon` or write “Use Poochon to check my work.”

## Update and remove

```sh
claude plugin marketplace update poochon
claude plugin update poochon@poochon
claude plugin uninstall poochon@poochon
```

Finish a running check before an update. Removing the plugin keeps your Missions, reports and evidence in `~/.poochon`.

## What the hook stores

For Poochon review commands only, it stores the session ID, subagent ID and type, tool call ID, time and a fingerprint of the interpreter, directory and arguments in `~/.poochon/hosts/claude-code`. The folder is private to your account. It does not store the command text, a path, your request, test output or other commands, and it sends nothing.

These records trust your computer account. They cannot detect someone who edits them by hand.

## If a review stays unverified

- **HOST_IDENTITY_MISSING**: run the check through the Skill in Claude Code, not in a separate terminal.
- **REVIEWER_IS_OWNER**: the development session cannot review its own work. Ask Poochon to start a separate reviewer.
- **REVIEWER_HOST_UNVERIFIED**: check that the plugin is enabled, then let the reviewer run the same command again.
- **Bash sandboxing is on**: allow writes to `~/.poochon` in your sandbox settings.
