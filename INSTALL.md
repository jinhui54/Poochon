# Install Poochon in one Codex project

Use an existing Git project you trust, a local Python 3.10+ interpreter on macOS and Codex with project Skills. Choose a working copy where you can run the usual tests against synthetic data. Skip any part of a test that would use real accounts, production services or payments.

## Install from your invitation

If your invitation includes the separate two-file kit, save its verified installer and preview archive together, keeping both filenames unchanged. Use the matching pair from your invitation. Check the installer’s origin before running it. It verifies the archive before using the packaged code. Stop on a mismatch.

Open a terminal at the root of the Git project you want to check. Replace `/path/to/` with the folder holding both files. Quote the full script path if it contains spaces.

```sh
python3 -ISB /path/to/poochon-install.py --project .
```

The installation adds the project Skill under `.agents/skills/poochon/`. The files may appear as untracked changes. Check the destination before continuing. Keep any existing local edits if setup reports a conflict.

**Already inside a verified, extracted archive?** The bundled installer is named `install.py`. Run the following from your project root, using the path to the extracted installer. Choose one installation method.

```sh
python3 -ISB /path/to/install.py --project .
```

## Confirm activation

Open the same project in Codex. Look for Poochon in the Skill picker and select `$poochon`. If it is missing, refresh the list or reopen the project. An installer success message only confirms installation. If Codex still cannot select the Skill, report the activation block to your inviter without sharing code or logs.

Try one requirement from a change you just made. For example, if your app supports account switching, ask in Codex.

> $poochon Check whether a slow response from account A can restore A’s links after I switch to B. Set the expectation from this requirement first. Use the existing project tests or a local browser with synthetic accounts only. Keep the code unchanged. Show the actual response order, visible links and any gaps.

Ask for the tested version, the expected and observed behavior and the local evidence you can inspect. If a browser or fixture is unavailable, keep that part unverified. The [demo](index.html) and [sample report](sample-report.html) are examples only.

Without a remote review invitation, keep the review local and label it accordingly. Remote quality review requires an invitation and separate approval of the minimum information to share. Keep credentials, raw project files, private reports and customer records out of remote requests. Your Codex usage terms still apply.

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
