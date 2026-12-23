# Claude Code distribution

Packaging for the Poochon plugin. The runtime in `poochon/` and the host adapter in `hosts/claude/` are the shared source. Nothing here copies or changes them.

| File | Purpose |
|---|---|
| `build.py` | Builds the plugin from one exact commit and runs `claude plugin validate --profile directory --strict` |
| `listing/` | Manifest, icon, README, privacy policy and the local-only hooks added to every build |
| `prerelease.md` | Known issues, added to the README with `--prerelease`, which also adds the candidate record that Doctor checks, for a build that goes to review before release |
| `marketplace.json` | Catalog for the project's own marketplace. It has no effect until it is copied to `.claude-plugin/marketplace.json` on `main` |

```
python3 distribution/claude/build.py --repo . --commit FULL_COMMIT --version 1.0.0 --effective-date YYYY-MM-DD --out /new/folder
```

The build also writes `<out>.SHA256SUMS`. The printed package digest is the SHA-256 of that file.

The same build goes to the `claude-plugin` branch, which both the project's own marketplace and the Anthropic directory listing read. The own marketplace is not the Anthropic directory.

## Release

1. Build from the accepted release commit. The build stops while a `[[PLACEHOLDER]]` is open.
2. Raise the version for every release. Claude Code offers an update only when it changes.
3. Push the build to `claude-plugin`. A `--prerelease` build may go there for directory review.
4. After release approval, copy `marketplace.json` to `.claude-plugin/` on `main`. **This makes the plugin installable by the public.**
5. In the Anthropic directory, keep "Auto-publish passing versions" off and select Publish only after release approval.

To withdraw a version, build the last good commit with a higher version number and push it.
