## Pre-release status

This is a test build, not the public release. It has not been submitted to Anthropic's plugin directory. The project's own marketplace is not open yet, so the install command below does not work.

Known issues:

- A new Claude Code session can list earlier checks but cannot resume them. Continue in the original conversation, or read the exported report.
- The report counts confirmed defects separately from failed checks, so it can show 0 defects after a first check failed. The failure itself stays in the history.
- Testing on real Claude Code so far covers an earlier build and one small project on macOS. A full independent review of this build is still to come.
