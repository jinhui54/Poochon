# Poochon for Claude Code

Use an approved package on macOS. For a local trial, use the clean exported plugin directory with its supplied manifest. A Git checkout includes extra files such as .git and will fail Doctor. Preserve unrecognized files and verify a fresh export before proceeding.

This package limits Poochon to local QA. Remote QI, activity sharing, online release checks and automatic changes to project instructions are unavailable. The host may count its own usage.

The plugin uses the same Runtime files as the Codex client, from the `poochon` folder of this repository. It adds a reviewer agent and a hook that records which Claude Code session or subagent runs a review command.

## Requirements

- macOS and Claude Code 2.1.355 or later
- `python3` 3.10 or later on your PATH. The macOS system Python is older.
- For a real QA conversation, sign in and choose a trusted local Git project with the change committed. Only approve a project you have reviewed.

## Install for a local review

Use an isolated Claude Code profile approved for this test. Check `claude plugin marketplace list` and `claude plugin list` first. Stop if there is an existing Poochon entry. Do not add a second copy. Use the update section only for a verified local installation. Claude Code and project tests can use the network independently of the plugin.

Use the folder containing `.claude-plugin`, `poochon` and `hosts`. Check the version in `.claude-plugin/plugin.json` and verify the files against the separately supplied checksums. Replace the example path below with the absolute path to that folder. Keep the quotes for spaces.

```sh
claude plugin marketplace add "/absolute/path/to/Poochon"
claude plugin install poochon@poochon
```

## Confirm the installed copy locally

You can check the files without starting a Claude conversation or running any tests.

1. Run `claude plugin marketplace list --json`. Check that the Poochon source is `directory` and the path matches the reviewed folder.
2. Run `claude plugin list --json`. Find one enabled `poochon@poochon` in this profile. Compare its version and installed files with the verified package. Stop on a missing or conflicting entry.
3. For a terminal check from an approved project, replace `<installPath>` with the **installed** path from step 2. Keep the quotes.

```sh
python3 -EsB "<installPath>/poochon/room.py" doctor
```

Check that Doctor exits successfully and both versions match the supplied build. Under `claudePlugin`, `CANDIDATE_UNRELEASED` identifies a local preview. `BUNDLED_RELEASE` means the installed files match the enclosed release record. Verify the source independently before installation. While offline the online version is `NOT_CHECKED` and Remote QI is `DISABLED`. Doctor does not verify a reviewer’s identity. The project checks require a real host session.

Stop on a missing manifest, unexpected file, changed content or version mismatch. A running Claude Code session may create regular process markers in `.in_use`. Leave them in place.

## Begin a separate QA check

Only after those checks, start a new authorized project session and confirm `/poochon:poochon` appears. Stop if it is missing. For new work, describe the requirement and ask “Use Poochon to verify this change.” Read the quality report, test plan and execution evidence. For an interrupted task, return to its original session and check status first.

## Update and remove

**Before you update, remove or reinstall**, finish any running check. Reinstalling can overwrite personal edits and extra files in the plugin cache. Check for changes first. If the files differ or Doctor reports `USER_MODIFIED`, stop and save your changes outside the cache. Ask before replacing anything. Run local Doctor with a verified installation before resuming QA.

Retain the last verified package, reviewed settings and QA records. Check `claude plugin marketplace list --json` again. Update only when the registered marketplace points to the reviewed local folder and that folder already contains the verified replacement. Stop if it points elsewhere.

```sh
claude plugin marketplace update poochon
claude plugin update poochon@poochon
```

Restart Claude Code and repeat the source, version, file and Doctor checks above. On failure or a stale version, pause QA. Keep the original session and evidence. If the previous installation is intact, leave it alone. Otherwise recover only with approval, using the last verified local package in the original marketplace folder. Remove only the unchanged plugin, refresh that local marketplace, install from it and check again. Never delete QA history to fix an installation.

To remove the plugin instead, use this separate command.

```sh
claude plugin uninstall poochon@poochon
```

Missions, reports and evidence live separately in `~/.poochon`. Plugin changes leave them in place.

## What the hook stores

When the Poochon reviewer starts, a hook saves the local session ID, reviewer ID, type and time. For a direct review command or reviewer handoff, it saves the participating IDs, tool call ID, timestamps and a fingerprint of the interpreter, working directory and arguments. The hook does not retain the command text, directory path, test output or unrelated commands. These records stay in `~/.poochon/hosts/claude-code` until you remove them.

These records trust your computer account. They cannot detect someone who edits them by hand.

## If a review stays unverified

If interrupted, first ask Poochon in the original authorized session to read the existing status and receipts without starting another run. Keep the result unverified if execution or identity is uncertain. Do not recreate the task, change evidence or assign yourself as reviewer.

- **HOST_IDENTITY_MISSING**: return to the original Claude Code session. A separate terminal cannot supply the identity.
- **REVIEWER_IS_OWNER**: check the original assignment. Only an independent reviewer may sign off. Resume with the assigned reviewer. If unavailable, use Poochon’s authorized reviewer handoff for that same task.
- **REVIEWER_HOST_UNVERIFIED**: keep the result `NOT_VERIFIED`. Check plugin status and the original session’s receipts before taking any further action. A missing receipt cannot tell you whether a command ran. Never repeat a test or write just to obtain a witness. Only the assigned reviewer can resume a confirmed pending review.
- **Local storage unavailable**: stop if the host cannot write its records under `~/.poochon`. Use the normal host approval flow. Do not disable sandboxing.
