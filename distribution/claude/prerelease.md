## Pre-release status

This version is submitted for review and is not the public release. It will be replaced by a tested build before it is offered to users. The project's own marketplace opens with that build, so its install command below does not work yet. To try this version:

```
git clone --branch claude-plugin https://github.com/jinhui54/Poochon.git poochon-plugin
claude --plugin-dir ./poochon-plugin
```

Known issues:

- A new Claude Code session cannot resume an earlier check. Continue in the original conversation, or read the exported report.
- An ordinary request may run a focused check without registering the full scope. Ask for "complete acceptance" to get the full test plan.
- The report can show 0 confirmed defects after a first check failed. The failure itself stays in the history.
- Some report text still shows `$poochon`. In Claude Code, use `/poochon:poochon`.
- Testing on real Claude Code so far covers one small project on macOS. An independent review of the final build is still to come.
