# Install Poochon · Free Alpha P04.15

This guide covers Codex. For Claude Code 0.11.1 Local QA on macOS or Linux, use the [Claude Code Marketplace installation guide](https://poochon.lynxworks.ai/claude-code.html#install).

Use an existing Git project you trust, a local Python 3.10+ interpreter on macOS and Codex with project Skills. Choose a working copy where you can run the usual tests against synthetic data. Skip any part of a test that would use real accounts, production services or payments.

## Let Codex install it or use your download

Use this guide only for [P04.15](https://github.com/jinhui54/Poochon/releases/tag/r2.3-preview.3.3-p04.15). Download the [official kit](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.15/poochon-kit.zip) and use the [matching checksums](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.15/SHA256SUMS). The kit SHA-256 is `33917c728883bf1b5705b61f3fad2dc6fa5ac3c20fe57d15d44f5503d870932b`. For offline instructions, open `START-HERE.html` in the unzipped folder. Doctor reports build `r2.3-preview.3.3-p04.15` after installation. The installer checks the inner archive before using it.

For the latest public version, use the [stable installation page](https://poochon.lynxworks.ai/install/). This guide describes P04.15.

Open your project in your signed-in Codex. Copy the install prompt below and paste it into that conversation. Codex locates and checks the downloaded files, then asks for any required permission.

> Install Poochon P04.15 for my Codex user on macOS. Check Python 3.10+ and existing project and user Skills first. Find the kit in Downloads or fetch https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.15/poochon-kit.zip if missing. Verify the kit against https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.15/SHA256SUMS before you unpack the outer ZIP in a temporary folder. Verify the installer and inner ZIP against the same checksums before running anything. Use the official installer with --user and normal permissions. If already installed, keep the same scope and offer a verified upgrade between checks. Stop on conflicts, modified files or a failed check. Preserve my code, settings and history. Confirm the loaded version and whether $poochon is available.

### Terminal alternative for one project only

Use one scope. The prompt above installs for the current user. To install only in a single project instead, run this from its root

```sh
python3 -ISB ~/Downloads/poochon-kit/poochon-install.py --project .
```

For a user installation, use `--user` instead of `--project .`. To uninstall, use the original scope and add `--remove`. User edits are protected. Existing evidence is retained.

For an unchanged Preview 3.2, P04.4, P04.5, P04.6, P04.7, P04.8, P04.9, P04.10, P04.11, P04.13 or P04.14 install, ask Codex to upgrade it with the Preview 3.3 installer’s explicit `--upgrade` option. For other or modified versions, check the matching guide before making changes. The installer preserves local Mission files and reports. Reopen the original Mission before requesting another design. Use your previous kit for removal if you are on [Preview 3.1](https://poochon.lynxworks.ai/preview-3.1/poochon-kit.zip) or [Preview 3](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3/poochon-kit.zip).

## Upgrade with Codex

> Check my Poochon installation against the latest official stable GitHub release. Keep all project changes and saved checks. When no check is running, verify the published manifest and kit, then upgrade the same installation with my normal permissions. Tell me the actual version loaded and reopen my last check without rerunning it.

The host can retrieve the release files for you. Older clients may need this instruction in their original conversation. A version check is optional. It contacts GitHub and sends no project or evidence content. If offline, continue using compatible local checks. If a newer record cannot be read, preserve it, update the reader and reopen the original task. Do not recreate the check.

After a failure keep the existing installation. If you need to revert a completed upgrade, save the old verified release before starting. Use the matching new kit to remove only an unchanged installation and reinstall the previous verified kit in the same location. An older client may not understand newer evidence. Preserve the original report and restore the newer version to resume. No automatic downgrade or background updates.

## Free access and feedback

Free during open alpha. Install for Codex without signup, invitation or a Poochon API key. Use `$poochon` with a local independent reviewer. Your Coding Agent usage costs still apply. Local checks and authorized remote professional design are part of the free open alpha, subject to service safety and global budget controls. Remote design uses only a minimal sanitized brief you authorize. Code, paths, raw inputs and evidence stay local and tests run independently in your local environment. A random installation ID persists across projects, while a separate revocable credential authenticates service requests. Only necessary request safety and ledger data go to the service.

For installation or upgrade issues, choose the Installation / Upgrade form in [GitHub Issues](https://github.com/jinhui54/Poochon/issues/new/choose) or email [Jarvis@lynxworks.ai](mailto:Jarvis@lynxworks.ai). The [website feedback note](https://poochon.lynxworks.ai/access.html#feedback) is a local draft that you choose whether to send. Include the host, version, the step that failed and the expected result. Leave out source code, credentials, sensitive logs and customer data. Use the [private security reporting channel](https://github.com/jinhui54/Poochon/security/advisories/new) for vulnerabilities.

### Optional activity sharing

Checks work without sharing. To help us see where checks stall, ask Codex to enable Poochon usage sharing for this project, or run `python3 -EsB ~/.agents/skills/poochon/room.py usage on` from a project root for the user-wide installation. For a project-only installation use `python3 -EsB .agents/skills/poochon/room.py usage on` there instead. Use `usage status` to see your support code and `usage off` to disable these optional signals for this project. The shared anonymous installation and its renewal credential are separate, and remain available to other projects. Enabling it does not upload previous checks.

For opted-in project commands with `--share-usage`, the client sends Poochon a random installation ID, an opaque check ID, the client build, protocol version and a stage such as started, assigned, expectations frozen, blocked, resumed, comparison matched or differed. No account name, local path, raw input, code, logs, model prompt or evidence is included. This optional analytics event is separate from necessary service request safety and ledger data. Network services can see normal connection metadata. Events go to the existing Poochon service logs and may remain there after opting out. A support code lets you identify your installation voluntarily. Offline checks and `POOCHON_OFFLINE=1` or `DO_NOT_TRACK=1` suppress these signals. A signal cannot certify a result. Website statistics are separately optional; after browser consent, they may send an allowlisted coarse channel from `?src` (reddit, x, cn, directory or unknown), never the page address or other query parameters.

## If you have the separate files

The [installer](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.15/poochon-install.py) and [client archive](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.15/poochon-preview.zip) are also available separately. Save the matching pair together, keeping both filenames unchanged. Check the installer’s origin before running it. It verifies the archive before using the packaged code. Stop on a mismatch.

Open a terminal at the root of the Git project you want to check. Replace `/path/to/` with the folder holding both files. Quote the full script path if it contains spaces.

```sh
python3 -ISB /path/to/poochon-install.py --project .
```

The project-only command adds the Skill under `.agents/skills/poochon/`. The files may appear as untracked changes. Check the destination before continuing. Keep any existing local edits if setup reports a conflict.

**Already inside a verified, extracted archive?** The bundled installer is named `install.py`. Run the following from your project root, using the path to the extracted installer. Choose one installation method.

```sh
python3 -ISB /path/to/install.py --project .
```

## Confirm installation

Open the same project in Codex. Look for Poochon in the Skill picker and select `$poochon`. If it is missing, refresh the list or reopen the project. An installer success message only confirms installation. If Codex still cannot select the Skill, [contact support](https://poochon.lynxworks.ai/access.html#feedback) with the step where you got stuck. Leave out source code, sensitive information from logs, credentials, and customer data.

Say `$poochon Verify my work.` in the conversation where you made the change. For more context, copy this prompt.

> $poochon Independently verify whether the feature I just implemented meets my original requirements. Run the necessary tests and give me an evidence-based quality report. Do not modify my application code or access production systems without my approval.

After you fix an issue, say `$poochon Verify the fix.` in the same conversation. You can also use this prompt.

> $poochon Recheck the same issue after my fix using the original requirements. Show what passed, what still fails, and what you could not verify.

Ask for the tested version, the expected and observed behavior and the local evidence you can inspect. If a browser or fixture is unavailable, keep that part unverified. The [demo](https://poochon.lynxworks.ai/#demo) and [sample report](https://poochon.lynxworks.ai/rebate.html) are examples only.

Keep local checks labeled as local. Review information before sharing it with a remote model. Keep credentials, raw project files, private reports and customer records out of remote requests. Your Codex usage terms still apply.

## Remove the Skill

Ask Codex to remove only the verified installation in its original scope and preserve your reports. For the user-wide installation use `python3 -ISB /path/to/poochon-install.py --user --remove` with the original downloaded pair.

### Project-only removal

Run this at the same project root with the original installer and archive together.

```sh
python3 -ISB /path/to/poochon-install.py --project . --remove
```

If you used the verified extracted archive, use its `install.py` with the same arguments.

```sh
python3 -ISB /path/to/install.py --project . --remove
```

Confirm removal in this project. Preserve any modified installation for manual review if removal stops. Treat your saved evidence separately and keep it private.

## Reuse a local test plan

Ask Codex to “Show my test library” in the same project. The original session can preview and approve the full set of frozen case summaries for a check. Review every item. If a single item is private, keep the whole set private.

Other sessions under the same computer account in this local Git project can read and export the approved set using its collection name. Collection names organize tests. They do not restrict access. Keep separate customers in separate trusted projects and use separate accounts where confidentiality requires it. A different local clone has its own library.

A later session can check a saved test reference against the current file. It still needs to check the requirements, run relevant tests and verify the outcome independently. Original sessions, private logs and permissions stay separate. Ask the original session to withdraw the shared definitions at any time. Copies already exported are outside that control.

### Choose the regression checks for this change

Ask `$poochon Which checks do we need to repeat for this change?` The local client can flag a changed Git tree even when the test file is identical. Codex uses the actual change and known dependencies to explain which checks matter. A reviewer checks that choice. Unknown dependencies still need investigation. Reusing a test never grants a new pass.

For a review with a registered scope, open **Quality Process** to see the recorded reasons for including or excluding cases. The evidence window is specific to the check. Recheck the environment, inputs and underlying rules before relying on a result.

### If a check has no receipt

Ask Poochon to check whether Codex has already run the test. Keep any existing output for independent review. A missing receipt cannot tell you whether the test ran. Only start a new run after checking prior activity and permissions.
