# Poochon

**AI Coding Independent Acceptance Agent for Codex** · Developer Preview

Your AI says it’s done. Is it really?

A buyer accepts a $29 price. By checkout the same code points to $39. In an isolated test, the app could reserve the higher amount without fresh consent. [See the failed check and the repair](CASES.md).

Poochon helps you check one promise to a user before you ship. Start with what the user should see, choose a case that could prove the change wrong, then compare the expected result with evidence from your project. You decide whether to accept the change.

[Open the website](https://poochon-web.vercel.app) · [Download the Codex kit](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.2/poochon-kit.zip) · [Install or remove](INSTALL.md) · [Read three cases](CASES.md) · [Sample report](sample-report.html)

Try the interactive demo on the [public website](https://poochon-web.vercel.app/). The Codex client is available to install now. [Request access](https://poochon-web.vercel.app/access.html) if you want the optional Alpha review service.

## Try it on your last change

1. Open the Git project in Codex. Pick a change you would otherwise check by hand. Use a disposable local setup with synthetic data.
2. Follow the [installation guide](INSTALL.md) with the public kit. Check the archive and proposed writes before running the installer. The project Skill lives in `.agents/skills/poochon/` and can appear as untracked files.
3. Check the Skill list in that project. If Poochon is missing, refresh the list or reopen the project. If it still does not appear, stop at installation and [share the blocked step](https://poochon-web.vercel.app/access.html#feedback).
4. Select `$poochon` in Codex and describe one outcome in your own words. Adapt this example to a feature you already have.

> $poochon Check the account switch we just changed. Use two local test accounts. After I switch to B, a delayed response from A must never put A’s links back on screen. Write down what would count as a failure before looking at the implementation. Use only approved local tools. Leave product files untouched. Show what happened and anything you could not verify.

## What to look for in the result

A useful report gives you a decision you can check. For the account switch, look for the actual order of the responses, which links appeared and whether the result survived a refresh. A screenshot of the final screen alone leaves the timing question open.

- **A failure** should include the shortest way to reproduce it and the consequence for the user. After a repair, rerun that same case and keep both results.
- **A pass** applies to the tested behavior, version and environment. It leaves other paths open.
- **A missing tool, identity or observation** should leave the affected check unverified. Ask for the smallest missing piece before proceeding.

## Scope of this preview

Poochon uses the tools your Codex environment already has permission to run. A browser check needs an available browser and local app. A database check needs an isolated database. Existing tests can help reproduce behavior. The expectation should come from the requirement, independently of what the code or its tests say.

Use a macOS Git checkout, Python 3.10 or newer, a Codex host exposing a session identity and an independent reviewer. Check committed revisions. An uncommitted change, unavailable native test dependencies or an unverified reviewer can block a verdict. The supported Skill invocation is `$poochon`. Native @ mentions have not been verified. The optional Alpha service can advise on a minimal authorized brief for invited users. A local-only review never contacts that service.

The optional Python shortcut covers a narrow set of integer rules in a self-contained function or command. It cannot establish what a user saw, which account had access or whether a payment settled.

Installing the public client creates no service account. Alpha service access is scoped and invite-only.

Check installation, Skill discovery and the first actual test separately. The demo and sample report illustrate the method. Neither runs a check on your project.

## Privacy and control

Keep customer records, credentials, production endpoints and real payments out of this trial. Keep raw evidence local and inspect logs and screenshots before sharing any excerpt. Codex has its own data handling and usage terms.

Ask for a local check using the project’s existing tools. A local review carries no remote verdict. Remote quality review requires an Alpha invitation and your explicit approval of the minimum information to share. An invitation gives no permission to transmit your project, deploy changes or charge a customer. No AI service credentials are needed in the client.

To exit, follow [removal instructions](INSTALL.md). Review saved evidence separately. Invited users can [copy a local feedback note](https://poochon-web.vercel.app/access.html#feedback) to their inviter without attaching code or raw logs.
