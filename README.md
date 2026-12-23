# Poochon by LynxWorks.AI

**Professional QA for your AI coding projects.**

Your coding agent builds. Poochon independently verifies.

When Claude Code finishes a change, Poochon has a separate reviewer test the committed result against what you originally asked for. The reviewer decides what should happen before looking at the code, can add checks that the developer's own tests left out, and runs them on your machine. You get a QA report that shows what passed, what failed, what could not be verified, and the evidence for each.

## Pre-release status

This version is submitted for review and is not the public release. It will be replaced by a tested build before it is offered to users. The project's own marketplace opens with that build, so its install command below does not work yet. To try this version:

```
git clone --branch claude-plugin https://github.com/jinhui54/Poochon.git poochon-plugin
claude --plugin-dir ./poochon-plugin
```

Known issues:

- A new Claude Code session cannot resume an earlier check. Continue in the original conversation, or read the exported report.
- An ordinary request may run a focused check without registering the full scope. Ask for "complete acceptance" to get the full test plan.
- The report can show 0 confirmed defects after a first check failed. The failure itself stays in the history.
- Some report text still shows `$poochon`. In Claude Code, use `/poochon:poochon`.
- Testing on real Claude Code so far covers one small project on macOS. An independent review of the final build is still to come.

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

If you installed Poochon from Claude's plugin directory, manage it there. You can also install it from the Poochon project's own marketplace on GitHub, which Anthropic does not run. The commands below are for that marketplace:

```
claude plugin install poochon --marketplace jinhui54/Poochon
```

If Git asks for an SSH key, put `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` before the command.

- **Update:** `claude plugin update poochon@poochon`, then restart Claude Code. Finish a running check first. Automatic updates are off until you turn them on under `/plugin`, Marketplaces.
- **Check the version:** `claude plugin list`
- **Remove:** `claude plugin uninstall poochon@poochon`

Reports, test cases and evidence are stored in `~/.poochon`, outside the plugin. Updating or removing the plugin leaves them in place. Delete that folder yourself if you no longer want them. If you also use Poochon in Codex, both share it.

## What it runs

- **Skill:** guides the check and runs the bundled client, which uses only the Python standard library. It does not download or install anything.
- **Reviewer agent:** `poochon-reviewer` works separately from the session that wrote the code. It can read your project, run commands and write its own review files. It is told not to edit product files. Claude Code's permission prompts still apply.
- **Review record hooks:** run on Bash commands and when a subagent starts. For Poochon review commands only, they save the session ID, subagent ID, tool call ID, working directory, exact command and time on your Mac.
- **Local-only hooks:** turn off Poochon's network features when a session starts. As a second safeguard, they refuse Poochon commands that ask for one. They are not a sandbox.
- **Your project's tests:** run on your machine with tools your project already has. They can use the network if your project does.

## What it sends

This edition sends nothing to Poochon. The bundled client is the same one used in other Poochon editions, so its code includes optional remote test design (Remote QI), usage sharing and online checks. All of them are switched off here.

Claude Code itself uses Anthropic's cloud models. Your conversation, and the code and test output that Claude reads, go to Anthropic under your own Claude terms. See [PRIVACY.md](PRIVACY.md).

## Limits

- A pass covers the tested behavior, commit and environment. It does not prove the project is free of bugs.
- Reviewer records trust your computer account. They cannot detect someone who edits them by hand.
- A missing reviewer or missing evidence is reported as unverified, not as a pass.

## Support

Write to Jarvis@lynxworks.ai. Leave out code, logs and customer data. Report security problems privately to the same address.

Poochon is operated by Hui Jin, an independent developer, under the LynxWorks.AI brand. It is not affiliated with or endorsed by Anthropic. Licensed under Apache-2.0.
