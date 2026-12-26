# Poochon

## Professional QA for your AI coding projects.

**Your coding agent builds. Poochon independently verifies.**

- Add missing test cases.
- Find bugs missed by existing tests.
- Get professional QA reports with real test results.

One Poochon, multiple coding agents. **Free Open Alpha. No Poochon account required.** [Install for Codex on macOS](https://poochon.lynxworks.ai/install/) · [Install for Claude Code 0.11.1](https://poochon.lynxworks.ai/claude-code.html#install) · [Supported Platforms](https://poochon.lynxworks.ai/install/#platforms)

[First check guide in English and Chinese](https://poochon.lynxworks.ai/first-check.html) · [Known limitations for Codex P04.15 and Claude Code 0.11.1](https://poochon.lynxworks.ai/install/#known-limitations)

[See a task-management QA report](https://poochon.lynxworks.ai/task-qa.html) with Codex self-tests, two additional browser checks, and a historical Poochon comparison on the same app revision. Preview 3.2 did not verify reviewer identity for that comparison. The additional checks passed and found no new bugs.

In an anonymized isolated review, a green CI run coexisted with a missing owner action in a supported view. Independent browser checks recorded the failure and subsequently verified the fix in the tested views. [View the full sample QA report](https://poochon.lynxworks.ai/qa-report.html) · [Download for Codex](https://github.com/jinhui54/Poochon/releases/).

[How to independently test AI-generated code](https://poochon.lynxworks.ai/task-qa.html#independent-ai-code) · [Verify a bug fix](https://poochon.lynxworks.ai/checkout.html#verify-ai-bug-fix) · [Regression testing example](https://poochon.lynxworks.ai/rebate-evidence.html#ai-regression-testing)

## Start in Claude Code

```
claude plugin install poochon --marketplace jinhui54/Poochon
```

Restart Claude Code and say "Use Poochon to check that the change I just committed does what I asked for." After a repair in the same conversation, say "Use Poochon to verify the fix for the failure it found." The plugin is distributed through the [Poochon project's own Marketplace](https://github.com/jinhui54/Poochon/blob/main/.claude-plugin/marketplace.json). See [requirements, updates, removal and data](https://poochon.lynxworks.ai/claude-code.html).

**A Poochon verdict is valid only when backed by a current, version-bound Quality Report and admitted independent evidence.** If Claude says Poochon passed and there is no Quality Report for that commit, treat the change as not verified.

Known limits of version 0.11.1:

- If the plugin is disabled or not running, Claude may run other tests and still credit Poochon. This happened once in our testing.
- Remote QI and project-default QA are unavailable in the Claude Code plugin.
- A new session can list earlier checks and approved test cases. Full execution of a saved case in a new check is unverified. Saved summaries omit the business rule, exact values and scripts. To continue a check, return to its original conversation.
- A failed check is not counted as a confirmed defect automatically. A report can show 0 confirmed defects after a failure that was later fixed. If one result covers several requirements, all of them can show as failed.
- Doctor compares installed files with a record inside the plugin. It does not prove where the plugin came from.
- Full Claude QA was verified on macOS. Linux verification covered public installation only. The tested Mac used macOS 15.6.1, Claude Code 2.1.355 and Python 3.14.7. Other version combinations are unverified. The source test `test_default_and_offline_do_not_fetch` still fails a Doctor assertion. Offline Doctor for the installed 0.11.1 plugin made zero network attempts in the observed check.

## Start in Codex

1. [Install the current public release for Codex](https://poochon.lynxworks.ai/install/) or [download the P04.15 kit for this revision](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.15/poochon-kit.zip). [See the stable channel](https://github.com/jinhui54/Poochon/releases/latest) for newer releases.
2. Open a trusted local Git project in Codex on macOS with Python 3.10+. Ask Codex to install or upgrade Poochon from the official release, verify the package before running it and check which Skill was loaded. Confirm normal permission prompts.
3. Say `$poochon Verify my work.` and look for a result with evidence and a report link. For a repair say `$poochon Verify the fix.` in the same conversation.

[Install, upgrade or restore a matching client](INSTALL.md) · [Version and compatibility notes](RELEASE.md)

> $poochon Independently verify whether the feature I just implemented meets my original requirements. Run the necessary tests and give me an evidence-based quality report. Do not modify my application code or access production systems without my approval.

Keep the original requirement in the active conversation. Before a build, ask Codex to arrange an independent check. After a build, ask it to verify the work. An independent result depends on the host providing a separate reviewer and actual project evidence.

Free to try. No Poochon account, invitation or API key required. Use your existing Codex. Codex usage still counts.

## What to look for in the result

Compare the original user requirement with the actual outcome. The report shows the tests and evidence, the confirmed finding and its user impact, and what the independent retest could verify.

- **A failure** should include the shortest way to reproduce it and the consequence for the user. After a repair, rerun that same case and keep both results.
- **A pass** applies to the tested behavior, version and environment. It leaves other paths open.
- **A missing tool, identity or observation** should leave the affected check unverified. Ask for the smallest missing piece before proceeding.

## Codex preview scope

Poochon uses the tools your Codex environment already has permission to run. A browser check needs an available browser and local app. A database check needs an isolated database. Existing tests can help reproduce behavior. The expectation should come from the requirement, independently of what the code or its tests say.

Use a macOS Git checkout, Python 3.10 or newer, a Codex host exposing a session identity and an independent reviewer. Check committed revisions. An uncommitted change, unavailable native test dependencies or an unverified reviewer can block a verdict. The supported Skill invocation is `$poochon`. Native @ mentions have not been verified. The Skill runs in your original Codex project with a local independent reviewer. Local checks remain available. Remote professional test design uses only a minimal sanitized brief you authorize. Actual tests remain local and independent.

The optional Python shortcut covers a narrow set of integer rules in a self-contained function or command. It cannot establish what a user saw, which account had access or whether a payment settled.

Installing the public Skill requires no Poochon account or service key.

Check installation, Skill discovery and the first actual test separately. The demo and sample report illustrate the method. Neither runs a check on your project.

## Privacy and control

For Claude Code, the plugin sends no data to Poochon. Claude Code itself uses Anthropic’s cloud models and handles what the host reads under the user's Claude terms. See the [Claude Code plugin privacy policy](https://github.com/jinhui54/Poochon/blob/75034a506dfc573291b5c019a178f51e55130586/PRIVACY.md). The optional remote design and client usage sharing described below apply to Codex.

Keep customer records, credentials, production endpoints and real payments out of this trial. Keep raw evidence local and inspect logs and screenshots before sharing any excerpt. Codex has its own data handling and usage terms.

Ask for a local check using the project’s existing tools. Review any information before sharing it with a remote model. No Poochon service key is needed. Existing Codex usage terms apply.

Activity sharing is off by default. [See what it sends and how to turn it off](INSTALL.md#optional-activity-sharing). Poochon is free to use with Codex. Client usage sharing can be turned on or off without affecting normal quality work. A random installation ID is reused across projects. Service authentication uses a separate revocable credential. Code, paths, raw inputs and evidence remain local. Only necessary request safety and ledger data are sent by the service. Optional website statistics use a separate browser ID and, after consent, may send a coarse channel from an allowlisted `?src` value without the page address.

To exit, follow [removal instructions](INSTALL.md). Review saved evidence separately.

## Feedback and contributions

[Open a GitHub issue](https://github.com/jinhui54/Poochon/issues/new/choose) for a public report or email [Jarvis@lynxworks.ai](mailto:Jarvis@lynxworks.ai) for support. The [website feedback note](https://poochon.lynxworks.ai/access.html#feedback) stays in your browser until you share it. Include the Poochon version, host and expected and actual behavior. Leave out source code, credentials, sensitive logs and customer data. Use the [private security reporting channel](https://github.com/jinhui54/Poochon/security/advisories/new) for vulnerabilities.

See [contribution guidelines](CONTRIBUTING.md) for feedback, documentation changes and pull requests.

## Reuse a local test plan in Codex

Ask Codex to “Show my test library” in the same project. The original session can preview and approve the full set of frozen case summaries for a check. Review every item. If a single item is private, keep the whole set private.

Other sessions under the same computer account in this local Git project can read and export the approved set using its collection name. Collection names organize tests. They do not restrict access. Keep separate customers in separate trusted projects and use separate accounts where confidentiality requires it. A different local clone has its own library.

A later session can check a saved test reference against the current file. It still needs to check the requirements, run relevant tests and verify the outcome independently. Original sessions, private logs and permissions stay separate. Ask the original session to withdraw the shared definitions at any time. Copies already exported are outside that control.

### Choose the regression checks for this change

Ask `$poochon Which checks do we need to repeat for this change?` The local client can flag a changed Git tree even when the test file is identical. Codex uses the actual change and known dependencies to explain which checks matter. A reviewer checks that choice. Unknown dependencies still need investigation. Reusing a test never grants a new pass.

For a review with a registered scope, open **Quality Process** to see the recorded reasons for including or excluding cases. The evidence window is specific to the check. Recheck the environment, inputs and underlying rules before relying on a result.
