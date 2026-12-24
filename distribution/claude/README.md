# Claude Code distribution

Packaging for the Poochon plugin. The runtime in `poochon/` and the host adapter in `hosts/claude/` are the shared source. Nothing here copies or changes them.

| File | Purpose |
|---|---|
| `build.py` | Builds the plugin from one exact commit and runs `claude plugin validate --profile directory --strict` |
| `check_install.py` | Installs a build over an older one from a git source in a throwaway home, then checks files, history, Doctor, removal and going back to the older build. Needs no sign-in and calls no model |
| `listing/` | Manifest, icon, README, privacy policy and the local-only hooks added to every build. It never replaces a source file, so `hosts/claude/README.md` and its recovery guidance come from the commit unchanged. The one exception is `poochon/README.md`, which describes the Codex install and is not a Runtime file |
| `prerelease.md` | Known issues, added to the README with `--prerelease`, which also adds the candidate record that Doctor checks, for a build that goes to review before release |
| `marketplace.json` | Template for the project's own marketplace. The live copy is `.claude-plugin/marketplace.json` on `main`, pinned to the accepted commit |

```
python3 distribution/claude/build.py --repo . --commit FULL_COMMIT --version 1.0.0 --effective-date YYYY-MM-DD --release-manifest /path/to/poochon-release.json --out /new/folder
```

`--release-manifest` adds the plugin's file hashes to a copy of that manifest inside the build. Use the manifest from the GitHub release of the same Runtime. That release does not need to change, because this edition checks only the copy inside the plugin. Use `--prerelease` instead for a test or review build.

The build also writes `<out>.SHA256SUMS`. The printed package digest is the SHA-256 of that file.

The same build goes to the `claude-plugin` branch, which both the project's own marketplace and the Anthropic directory listing read. The own marketplace is not the Anthropic directory.

## Release

1. Build from the accepted release commit with a higher version. Claude Code offers an update only when the version changes. The build stops while a `[[PLACEHOLDER]]` is open.
2. Run `python3 distribution/claude/check_install.py --old OLDER_BUILD --new NEW_BUILD`. Every check must pass.
3. Push the build to `claude/plugin-candidate`, which the directory does not track. Have an independent reviewer accept that commit in Claude Code on a Mac, installed from git and not from a local folder.
4. Push the same commit to `claude-plugin`. A `--prerelease` build may go there earlier for directory review.
5. After release approval, copy `marketplace.json` to `.claude-plugin/` on `main` and add `"sha": "<accepted commit>"` to its `source`. Users then get only the accepted build, even if the branch moves. **This makes the plugin installable by the public.**
6. In the Anthropic directory, keep "Auto-publish passing versions" off. Select Publish only when the Versions page shows the accepted commit.

To close the marketplace, remove `.claude-plugin/marketplace.json` from `main`. To withdraw a version, build the last good commit with a higher version number, push it and update the `sha`.
