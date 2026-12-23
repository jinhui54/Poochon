## Pre-release status

This version is submitted for review and is not the public release. It will be replaced by a tested build before it is offered to users. The project's own marketplace opens with that build, so its install command below does not work yet. To try this version:

```
git clone --branch claude-plugin https://github.com/jinhui54/Poochon.git poochon-plugin
claude --plugin-dir ./poochon-plugin
```

Known issues:

- A new Claude Code session can list earlier checks but cannot resume them. Continue in the original conversation, or read the exported report.
- The report counts confirmed defects separately from failed checks, so it can show 0 defects after a first check failed. The failure itself stays in the history.
- Testing on real Claude Code so far covers an earlier build and one small project on macOS. A full independent review of this build is still to come.
