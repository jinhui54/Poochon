# Poochon

**AI Coding Independent Acceptance Agent for Codex** · Free Open Alpha

Your AI says it’s done. Is it really?

A buyer accepts a $29 price. By checkout the same code points to $39. In an isolated test, the app could reserve the higher amount without fresh consent. [See the failed check and the repair](CASES.md).

Poochon helps you check one promise to a user before you ship. Start with what the user should see, choose a case that could prove the change wrong, then compare the expected result with evidence from your project. You decide whether to accept the change.

[Current Open Alpha installation](https://poochon.lynxworks.ai/#install) · [Preview 3.3 guide and checksums](https://poochon.lynxworks.ai/preview-3.3/) · [Preview 3.3 GitHub prerelease](https://github.com/jinhui54/Poochon/releases/tag/r2.3-preview.3.3) · [Earlier downloads](https://poochon.lynxworks.ai/preview-3.2/) · [Install or remove](INSTALL.md) · [Read three cases](CASES.md) · [Sample report](https://poochon.lynxworks.ai/rebate.html)

Try the interactive demo on the [public website](https://poochon.lynxworks.ai/). Install for Codex and run local independent checks now. Free during open alpha. No Poochon signup, invitation or API key. Use your existing Codex sign-in. Your Coding Agent usage costs still apply. Local checks and authorized remote professional design are part of the free open alpha, subject to service safety and global budget controls. [Install and share feedback](https://poochon.lynxworks.ai/access.html).

## Install with your AI agent

Paste this in Codex while working in your Git project.

> Install Poochon Preview 3.3 using https://poochon.lynxworks.ai/preview-3.3/. Check compatibility, verify the official release, install the Skill in this Git project, and confirm Codex can use it. Leave application code unchanged. Skip production access and tests.

## Try it on your last change

1. Open the Git project in Codex. Pick a change you would otherwise check by hand. Use a disposable local setup with synthetic data.
2. Follow the [installation guide](INSTALL.md) with the public kit. Check the archive and proposed writes before running the installer. The project Skill lives in `.agents/skills/poochon/` and can appear as untracked files.
3. Check the Skill list in that project. If Poochon is missing, refresh the list or reopen the project. If it still does not appear, stop at installation and [share the blocked step](https://poochon.lynxworks.ai/access.html#feedback).
4. Select `$poochon` in Codex and describe one outcome in your own words. Adapt this example to a feature you already have.

> $poochon Check the account switch we just changed. Use two local test accounts. After I switch to B, a delayed response from A must never put A’s links back on screen. Write down what would count as a failure before looking at the implementation. Use only approved local tools. Leave product files untouched. Show what happened and anything you could not verify.

## What to look for in the result

A useful report gives you a decision you can check. For the account switch, look for the actual order of the responses, which links appeared and whether the result survived a refresh. A screenshot of the final screen alone leaves the timing question open.

- **A failure** should include the shortest way to reproduce it and the consequence for the user. After a repair, rerun that same case and keep both results.
- **A pass** applies to the tested behavior, version and environment. It leaves other paths open.
- **A missing tool, identity or observation** should leave the affected check unverified. Ask for the smallest missing piece before proceeding.

## Scope of this preview

Poochon uses the tools your Codex environment already has permission to run. A browser check needs an available browser and local app. A database check needs an isolated database. Existing tests can help reproduce behavior. The expectation should come from the requirement, independently of what the code or its tests say.

Use a macOS Git checkout, Python 3.10 or newer and signed-in Codex with project Skills, a session identity and independent reviewer support. Check committed revisions. An uncommitted change, unavailable native test dependencies or an unverified reviewer can block a verdict. The supported Skill invocation is `$poochon`. Native @ mentions have not been verified. The Skill uses your original Codex project. A separate reviewer must freeze expectations and verify evidence. If the host cannot provide an independent reviewer, the result stays unverified. If remote design is unavailable, the same task can continue locally when an independent reviewer is available. Remote professional test design uses only a minimal sanitized brief you authorize. Actual tests remain local and independent.

The optional Python shortcut covers a narrow set of integer rules in a self-contained function or command. It cannot establish what a user saw, which account had access or whether a payment settled.

Installing the public Skill requires no Poochon account or service key.

Check installation, Skill discovery and the first actual test separately. The demo and sample report illustrate the method. Neither runs a check on your project.

## Privacy and control

Keep customer records, credentials, production endpoints and real payments out of this trial. Keep raw evidence local and inspect logs and screenshots before sharing any excerpt. Codex has its own data handling and usage terms.

Ask for a local check using the project’s existing tools. Review any information before sharing it with a remote model. No Poochon service key is needed. Existing Codex usage terms apply.

Activity sharing is off by default. [See what it sends and how to turn it off](INSTALL.md#optional-activity-sharing). Poochon is free to use with Codex. Client usage sharing can be turned on or off without affecting normal quality work. A random installation ID is reused across projects. Service authentication uses a separate revocable credential. Code, paths, raw inputs and evidence remain local. Only necessary request safety and ledger data are sent by the service. Optional website statistics use a separate browser ID and, after consent, may send a coarse channel from an allowlisted `?src` value without the page address.

To exit, follow [removal instructions](INSTALL.md). Review saved evidence separately. You can [copy a local feedback note](https://poochon.lynxworks.ai/access.html#feedback) without attaching code or raw logs.
