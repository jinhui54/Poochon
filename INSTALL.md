# Install Poochon · Free Alpha P04.7

Use an existing Git project you trust, a local Python 3.10+ interpreter on macOS and Codex with project Skills. Choose a working copy where you can run the usual tests against synthetic data. Skip any part of a test that would use real accounts, production services or payments.

## One download

Use this guide only for [P04.7](https://github.com/jinhui54/Poochon/releases/tag/r2.3-preview.3.3-p04.7). If the tag is not yet published, use the [previous release and guide](https://github.com/jinhui54/Poochon/releases/tag/r2.3-preview.3.2). Download the [official kit](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.7/poochon-kit.zip) and use the [matching checksums](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3.3-p04.7/SHA256SUMS). The kit SHA-256 is `dd96c830194b250fa2c75edc0abf63f50933475027e6b3ec3b6215186a327052`. Open `START-HERE.html` in the unzipped folder. Doctor reports build `r2.3-preview.3.3-p04.7` after installation. The installer checks the inner archive before using it.

Open your project in your signed-in Codex. Copy the install prompt below and paste it into that conversation. Codex locates and checks the downloaded files, then asks for any required permission.

> Install Poochon Preview 3.3 in this project. Use the P04.7 release kit and compare its files with the trusted SHA256SUMS for that exact version. If needed, unpack the outer ZIP once into a temporary folder. Keep the inner ZIP closed next to its installer. Check macOS, Python 3.10+ and the project’s Git root. Use the official installer with normal permission prompts. Leave app code and Poochon history untouched. Tell me if $poochon is available and how to recover if a step fails.

### Terminal alternative

From your project root, run

```sh
python3 -ISB ~/Downloads/poochon-kit/poochon-install.py --project .
```

To uninstall this version, use the same command with `--remove`. User edits are protected. Existing evidence is retained.

For an unchanged Preview 3.2, P04.4, P04.5 or P04.6 install, ask Codex to upgrade it with the Preview 3.3 installer’s explicit `--upgrade` option. For other or modified versions, check the matching guide before making changes. The installer preserves local Mission files and reports. Reopen the original Mission before requesting another design. Use your previous kit for removal if you are on [Preview 3.1](https://poochon.lynxworks.ai/preview-3.1/poochon-kit.zip) or [Preview 3](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3/poochon-kit.zip).

## Upgrade with Codex

> Check my Poochon installation against the latest official stable GitHub release. Keep all project changes and saved checks. When no check is running, verify the published manifest and kit, then upgrade the same installation with my normal permissions. Tell me the actual version loaded and reopen my last check without rerunning it.

The host can retrieve the release files for you. Older clients may need this instruction in their original conversation. A version check is optional. It contacts GitHub and sends no project or evidence content. If offline, continue using compatible local checks. If a newer record cannot be read, preserve it, update the reader and reopen the original task. Do not recreate the check.

After a failure keep the existing installation. If you need to revert a completed upgrade, save the old verified release before starting. Use the matching new kit to remove only an unchanged installation and reinstall the previous verified kit in the same location. An older client may not understand newer evidence. Preserve the original report and restore the newer version to resume. No automatic downgrade or background updates.

## Free access and feedback

Free during open alpha. Install for Codex without signup, invitation or a Poochon API key. Use `$poochon` with a local independent reviewer. Your Coding Agent usage costs still apply. Local checks and authorized remote professional design are part of the free open alpha, subject to service safety and global budget controls. Remote design uses only a minimal sanitized brief you authorize. Code, paths, raw inputs and evidence stay local and tests run independently in your local environment. A random installation ID persists across projects, while a separate revocable credential authenticates service requests. Only necessary request safety and ledger data go to the service.

You can [copy a local feedback note](https://poochon.lynxworks.ai/access.html#feedback). Leave out secrets, source files, raw evidence and customer data. The timestamp summary is optional and stays in the browser until you copy or save it.

### Optional activity sharing

Checks work without sharing. To help us see where checks stall, ask Codex to enable Poochon usage sharing for this project, or run `python3 -EsB .agents/skills/poochon/room.py usage on` from a project root. Use `usage status` to see your support code and `usage off` to disable these optional signals for this project. The shared anonymous installation and its renewal credential are separate, and remain available to other projects. Enabling it does not upload previous checks.

For opted-in project commands with `--share-usage`, the client sends Poochon a random installation ID, an opaque check ID, the client build, protocol version and a stage such as started, assigned, expectations frozen, blocked, resumed, comparison matched or differed. No account name, local path, raw input, code, logs, model prompt or evidence is included. This optional analytics event is separate from necessary service request safety and ledger data. Network services can see normal connection metadata. Events go to the existing Poochon service logs and may remain there after opting out. A support code lets you identify your installation voluntarily. Offline checks and `POOCHON_OFFLINE=1` or `DO_NOT_TRACK=1` suppress these signals. A signal cannot certify a result. Website statistics are separately optional; after browser consent, they may send an allowlisted coarse channel from `?src` (reddit, x, cn, directory or unknown), never the page address or other query parameters.

## If you have the separate files

The [installer](site/preview-3.3/poochon-install.py) and [client archive](site/preview-3.3/poochon-preview.zip) are also available separately. Save the matching pair together, keeping both filenames unchanged. Check the installer’s origin before running it. It verifies the archive before using the packaged code. Stop on a mismatch.

Open a terminal at the root of the Git project you want to check. Replace `/path/to/` with the folder holding both files. Quote the full script path if it contains spaces.

```sh
python3 -ISB /path/to/poochon-install.py --project .
```

The installation adds the project Skill under `.agents/skills/poochon/`. The files may appear as untracked changes. Check the destination before continuing. Keep any existing local edits if setup reports a conflict.

**Already inside a verified, extracted archive?** The bundled installer is named `install.py`. Run the following from your project root, using the path to the extracted installer. Choose one installation method.

```sh
python3 -ISB /path/to/install.py --project .
```

## Confirm installation

Open the same project in Codex. Look for Poochon in the Skill picker and select `$poochon`. If it is missing, refresh the list or reopen the project. An installer success message only confirms installation. If Codex still cannot select the Skill, [share the activation block](https://poochon.lynxworks.ai/access.html#feedback) without code or logs.

Say `$poochon Verify my work.` in the conversation where you made the change. For more context, copy this prompt.

> $poochon Independently verify whether the feature I just implemented meets my original requirements. Run the necessary tests and give me an evidence-based quality report. Do not modify my application code or access production systems without my approval.

After you fix an issue, say `$poochon Verify the fix.` in the same conversation. You can also use this prompt.

> $poochon Recheck the same issue after my fix using the original requirements. Show what passed, what still fails, and what you could not verify.

Ask for the tested version, the expected and observed behavior and the local evidence you can inspect. If a browser or fixture is unavailable, keep that part unverified. The [demo](https://poochon.lynxworks.ai/#demo) and [sample report](https://poochon.lynxworks.ai/rebate.html) are examples only.

Keep local checks labeled as local. Review information before sharing it with a remote model. Keep credentials, raw project files, private reports and customer records out of remote requests. Your Codex usage terms still apply.

## Remove the project Skill

Run this at the same project root with the original installer and archive together.

```sh
python3 -ISB /path/to/poochon-install.py --project . --remove
```

If you used the verified extracted archive, use its `install.py` with the same arguments.

```sh
python3 -ISB /path/to/install.py --project . --remove
```

Confirm removal in this project. Preserve any modified installation for manual review if removal stops. Treat your saved evidence separately and keep it private.
