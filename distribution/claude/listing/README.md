# Poochon by LynxWorks.AI

**Professional QA for your AI coding projects.**

Your coding agent builds. Poochon independently verifies.

When Claude Code finishes a change, Poochon has a separate reviewer test the committed result against what you originally asked for. The reviewer decides what should happen before looking at the code, can add checks that the developer's own tests left out, and runs them on your machine. You get a QA report that shows what passed, what failed, what could not be verified, and the evidence for each.

## Requirements

- Claude Code 2.1.355 or later on macOS. Poochon does not run in claude.ai chat. Cowork is not tested.
- Python 3.10 or later as `python3` on your PATH. The Python that comes with macOS is older.
- A trusted local Git project with the change committed.

You do not need a Poochon account or API key. Your normal Claude usage applies.

## Try it

Start in the conversation where you described the feature.

1. **Check finished work:** "Use Poochon to check that the change I just committed does what I asked for."
2. **Retest a fix:** "Use Poochon to verify the fix for the failure it found."
3. **Get the full set of reports:** "Use Poochon for complete acceptance of this change, with a test plan, the evidence and a quality report."

You can also call the Skill with `/poochon:poochon`. See real reports for [a task manager](https://poochon.lynxworks.ai/task-qa.html) and [an edit permission bug](https://poochon.lynxworks.ai/qa-report.html). Both come from earlier runs outside this plugin and state their own limits.

## Install, update and remove

This plugin comes from the Poochon project's own marketplace on GitHub. Anthropic does not run or review that marketplace.

```
claude plugin install poochon --marketplace jinhui54/Poochon
```

If Git asks for an SSH key, put `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` before the command.

- **Update:** `claude plugin update poochon@poochon`, then restart Claude Code. Finish a running check first. Automatic updates are off until you turn them on under `/plugin`, Marketplaces.
- **Check the version:** `claude plugin list`
- **Remove:** `claude plugin uninstall poochon@poochon`

If a review stays unverified, see [what each message means](hosts/claude/README.md#if-a-review-stays-unverified). If the review is unverified, preserve the original evidence. Check whether the command already ran and inspect its receipt before any retry. Stop if its outcome is unknown. Keep existing permission limits and ask the owner before any change. The install and update steps on that page are for a local copy of the plugin.

Reports, test cases and evidence are stored in `~/.poochon`, outside the plugin. Updating or removing the plugin leaves them in place. Delete that folder yourself if you no longer want them. If you also use Poochon in Codex, both share it.

## What it runs

- **Skill:** guides the check and runs the bundled client, which uses only the Python standard library. It does not download or install anything.
- **Reviewer agent:** `poochon-reviewer` works separately from the session that wrote the code. It can read your project, run commands and write its own review files. It is told not to edit product files. Claude Code's permission prompts still apply.
- **Review record hooks:** run when the Poochon reviewer starts, and before and after Bash commands that mention `room.py`. When the Poochon reviewer starts, the plugin saves the session ID, reviewer agent ID, agent type and time locally, even if the reviewer runs no command. Each review command or reviewer handoff adds a record with the IDs of the session, agent and tool call, a fingerprint, and the start and finish times. A finish record does not say whether the command succeeded. The command text and its output are not saved. The records stay on your Mac in `~/.poochon/hosts/claude-code`.
- **Local-only hooks:** run when a session starts and before each Bash command. They turn off Poochon's network features and refuse Poochon commands that ask for one. They store nothing. They are not a sandbox.
- **Your project's tests:** run on your machine with tools your project already has. They can use the network if your project does.

When you install the plugin, Claude Code warns that hooks can approve or change shell commands. These hooks do neither. They record review commands and refuse Poochon's network options.

## What it sends

This edition sends nothing to Poochon. The bundled client is the same one used in other Poochon editions, so its code includes optional remote test design (Remote QI), usage sharing and online checks. All of them are switched off here.

Claude Code itself uses Anthropic's cloud models. Your conversation, and the code and test output that Claude reads, go to Anthropic under your own Claude terms. See [PRIVACY.md](PRIVACY.md).

## Limits

- A pass covers the tested behavior, commit and environment. It does not prove the project is free of bugs.
- Reviewer records trust your computer account. They cannot detect someone who edits them by hand.
- The local check, Doctor, compares the installed files with a record inside the plugin. It finds ordinary changes, but not some edits to that record, or files and record changed together. It does not prove where the plugin came from.
- A missing reviewer or missing evidence is reported as unverified, not as a pass.
- A new Claude Code session can list earlier checks in the same project. To continue one, return to the conversation where it started.

## Support

Write to Jarvis@lynxworks.ai. Leave out code, logs and customer data. Report security problems privately to the same address.

Poochon is operated by Hui Jin, an independent developer, under the LynxWorks.AI brand. It is not affiliated with or endorsed by Anthropic. Licensed under Apache-2.0.
