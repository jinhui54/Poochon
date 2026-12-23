# Claude Code adapter

The reviewer agent and hooks that connect Poochon to Claude Code. See the [plugin README](../../README.md) for installation, use and limits, and the [privacy policy](../../PRIVACY.md) for what is stored.

If a review stays unverified:

- **HOST_IDENTITY_MISSING**: run the check through the Skill in Claude Code, not in a separate terminal.
- **REVIEWER_IS_OWNER**: the session that wrote the code cannot review it. Ask Poochon to start a separate reviewer.
- **REVIEWER_HOST_UNVERIFIED**: check that the plugin is enabled, then let the reviewer run the same command again.
- **Bash sandboxing is on**: allow writes to `~/.poochon` in your sandbox settings.
