# Install Poochon · Free Open Alpha

Use an existing Git project you trust, a local Python 3.10+ interpreter on macOS and signed-in Codex with project Skills and an independent reviewer. Choose a working copy where you can run the usual tests against synthetic data. Skip any part of a test that would use real accounts, production services or payments.

## Install with your AI agent

Paste the [versioned installation instruction](README.md#install-with-your-ai-agent) into Codex in your Git project, or follow the same steps manually.

## One download

Save the [Preview 3.3 Codex kit](https://poochon.lynxworks.ai/preview-3.3/poochon-kit.zip) from the official guide or the [named GitHub prerelease](https://github.com/jinhui54/Poochon/releases/tag/r2.3-preview.3.3). For future versions, start at the [current install page](https://poochon.lynxworks.ai/#install). Compare its SHA-256 with the [official checksums](https://poochon.lynxworks.ai/preview-3.3/#verify). Extract it once into Downloads, verify the extracted installer and client archive against the same checksums, and keep the inner ZIP closed. The installer verifies the inner archive before using it.

From your project root, run

```sh
python3 -ISB ~/Downloads/poochon-kit/poochon-install.py --project .
```

To uninstall this version, use the same command with `--remove`. User edits are protected. Existing evidence is retained.

For a pristine [Preview 3.2](https://poochon.lynxworks.ai/preview-3.2/) installation, add `--upgrade` explicitly. The installer checks every file against the released Preview 3.2 bytes before replacing the Skill on a supported local macOS filesystem. It refuses modified or unknown installations and preserves Mission files and reports. Use the matching old kit for other versions, including [Preview 3.1](https://poochon.lynxworks.ai/preview-3.1/poochon-kit.zip) or [Preview 3](https://github.com/jinhui54/Poochon/releases/download/r2.3-preview.3/poochon-kit.zip). Reopen an existing Mission before requesting another design.

## Free access and feedback

Free during open alpha. Install for Codex without signup, invitation or a Poochon API key. Use `$poochon` with a local independent reviewer. Your Coding Agent usage costs still apply. Local checks and authorized remote professional design are part of the free open alpha, subject to service safety and global budget controls. Remote design uses only a minimal sanitized brief you authorize. Code, paths, raw inputs and evidence stay local and tests run independently in your local environment. A random installation ID persists across projects, while a separate revocable credential authenticates service requests. Only necessary request safety and ledger data go to the service.

You can [copy a local feedback note](https://poochon.lynxworks.ai/access.html#feedback). Leave out secrets, source files, raw evidence and customer data. The timestamp summary is optional and stays in the browser until you copy or save it.

### Optional activity sharing

Checks work without sharing. To help us see where checks stall, ask Codex to enable Poochon usage sharing for this project, or run `python3 -EsB .agents/skills/poochon/room.py usage on` from a project root. Use `usage status` to see your support code and `usage off` to disable these optional signals for this project. The shared anonymous installation and its renewal credential are separate, and remain available to other projects. Enabling it does not upload previous checks.

For opted-in project commands with `--share-usage`, the client sends Poochon a random installation ID, an opaque check ID, the client build, protocol version and a stage such as started, assigned, expectations frozen, blocked, resumed, comparison matched or differed. No account name, local path, raw input, code, logs, model prompt or evidence is included. This optional analytics event is separate from necessary service request safety and ledger data. Network services can see normal connection metadata. Events go to the existing Poochon service logs and may remain there after opting out. A support code lets you identify your installation voluntarily. Offline checks and `POOCHON_OFFLINE=1` or `DO_NOT_TRACK=1` suppress these signals. A signal cannot certify a result. Website statistics are separately optional; after browser consent, they may send an allowlisted coarse channel from `?src` (reddit, x, cn, directory or unknown), never the page address or other query parameters.

## If you have the separate files

The [installer](https://poochon.lynxworks.ai/preview-3.3/poochon-install.py) and [client archive](https://poochon.lynxworks.ai/preview-3.3/poochon-preview.zip) are also available separately. Save the matching pair together, keeping both filenames unchanged. Check the installer’s origin before running it. It verifies the archive before using the packaged code. Stop on a mismatch.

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

Open the same project in Codex. Look for Poochon in the Skill picker and select `$poochon`. If it is missing, refresh the list or reopen the project. Once discovered, have Codex run the installed Doctor as shown in the [versioned guide](https://poochon.lynxworks.ai/preview-3.3/#confirm). An installer success message confirms only the file installation. If Codex still cannot select the Skill, [share the activation block](https://poochon.lynxworks.ai/access.html#feedback) without code or logs.

Try one requirement from a change you just made. For example, if your app supports account switching, ask in Codex.

> $poochon Check whether a slow response from account A can restore A’s links after I switch to B. Set the expectation from this requirement first. Use the existing project tests or a local browser with synthetic accounts only. Keep the code unchanged. Show the actual response order, visible links and any gaps.

Ask for the tested version, the expected and observed behavior and the local evidence you can inspect. If remote design is unavailable, ask to continue the same check with an independent local reviewer. If the prior request is still running or its outcome is unknown, keep its original receipt and check its status before any new request. If a browser or fixture is unavailable, keep that part unverified. The [demo](https://poochon.lynxworks.ai/#demo) and [sample report](https://poochon.lynxworks.ai/rebate.html) are examples only.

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
