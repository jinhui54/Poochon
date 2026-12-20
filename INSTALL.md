# Install the Poochon Developer Preview

Use an existing Git project you trust, a local Python 3.10+ interpreter on macOS and Codex with project Skills. Choose a working copy where you can run the usual tests against synthetic data. Skip any part of a test that would use real accounts, production services or payments.

## One download

Save the [Codex kit](https://poochon-web.vercel.app/poochon-kit.zip) from the [public website](https://poochon-web.vercel.app/). Extract it once into Downloads. Keep the inner ZIP closed. The kit SHA-256 is `da07104a411f4120b29c4f8bbf3305b6e1ae87756ecd1af8b925c2336414a9e8`. The kit pins the client snapshot `467202be7ad6768b2fdad964abd13ce615b54ff3`. The installer checks the inner archive before using it.

From your project root, run

```sh
python3 -ISB ~/Downloads/poochon-kit/poochon-install.py --project .
```

To uninstall this version, use the same command with `--remove`. User edits are protected. Existing evidence is retained.

If you tried a previous preview, remove that exact Skill using its matching kit before installing this one. Keep old reports for reference. Start a fresh comparison before relying on a result.

## Alpha service and feedback

[Request optional Alpha service access](https://poochon-web.vercel.app/access.html). The public client works without an invitation for local checks. Remote quality review requires a scoped invitation and explicit consent to the brief shared with the service. Keep the invitation file outside Git and activate it once with the Skill. No AI credentials belong in the client. A download or install does not activate remote access. Codex usage may still cost you money.

Invited users can [copy a local feedback note](https://poochon-web.vercel.app/access.html#feedback) and send it to their inviter. Leave out secrets, source files, raw evidence and customer data. The timestamp summary is optional and stays in the browser until you copy or save it.

## If you have the separate files

The [installer](https://poochon-web.vercel.app/poochon-install.py) and [client archive](https://poochon-web.vercel.app/poochon-preview.zip) are also available separately. Save the matching pair together, keeping both filenames unchanged. Check the installer’s origin before running it. It verifies the archive before using the packaged code. Stop on a mismatch.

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

Open the same project in Codex. Look for Poochon in the Skill picker and select `$poochon`. If it is missing, refresh the list or reopen the project. An installer success message only confirms installation. If Codex still cannot select the Skill, [share the activation block](https://poochon-web.vercel.app/access.html#feedback) without code or logs.

Try one requirement from a change you just made. For example, if your app supports account switching, ask in Codex.

> $poochon Check whether a slow response from account A can restore A’s links after I switch to B. Set the expectation from this requirement first. Use the existing project tests or a local browser with synthetic accounts only. Keep the code unchanged. Show the actual response order, visible links and any gaps.

Ask for the tested version, the expected and observed behavior and the local evidence you can inspect. If a browser or fixture is unavailable, keep that part unverified. The [demo](https://poochon-web.vercel.app/#demo) and [sample report](https://poochon-web.vercel.app/rebate.html) are examples only.

Keep local checks labeled as local. Remote quality review requires an Alpha invitation and separate approval of the minimum information to share. Keep credentials, raw project files, private reports and customer records out of remote requests. Your Codex usage terms still apply.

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
