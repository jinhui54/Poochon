# Poochon privacy policy

Effective date: [[EFFECTIVE_DATE]]

This policy covers the Poochon by LynxWorks.AI plugin for Claude Code. It is operated by Hui Jin, an independent developer ("we" in this policy). LynxWorks.AI is a brand name, not a registered company. Contact for privacy, support and security: Jarvis@lynxworks.ai.

**In short:** this plugin works on your computer and sends nothing to Poochon. Claude Code, which runs it, uses Anthropic's cloud models.

## 1. What Poochon processes on your computer

Poochon reads your original request, the Git commit being checked, and the test output and evidence for that check. Its hooks look at Bash commands on your computer to find Poochon commands. When the Poochon reviewer starts, the plugin saves the session ID, reviewer agent ID, agent type and time locally, even if the reviewer runs no command.

When a Poochon review command or reviewer handoff runs, the hooks save a separate record: the session ID, the reviewer's ID and type if a reviewer runs it, the tool call ID, the start and finish times, and a fingerprint (SHA-256) of the interpreter path, working directory and arguments.

These records show which agent ran a review. They do not say whether a command succeeded. The hooks do not save the command text, the folder path, the output or other commands. The records are in `~/.poochon/hosts/claude-code`. This edition does not send them.

## 2. What Claude Code processes in the cloud

Claude Code runs the review. Your conversation, and the code, files and command output that Claude reads during a check, are sent to Anthropic's models. Your own agreement and settings with Anthropic decide how that data is used and kept. Poochon does not control this and does not receive a copy.

## 3. Test cases, evidence and reports

Poochon stores these in `~/.poochon` in your user account. They contain your original request and can contain file paths, test data and output. Poochon also creates a random installation ID and key there. This edition does not send them.

A new Claude Code session in the same project can list short summaries of earlier checks and any test cases you approved for that project. It stays on your computer, but Claude reads what it lists.

The files stay until you delete them, including after you remove the plugin. Anyone with access to your user account or its backups may be able to read them. If you export or share a report, you decide who gets it.

## 4. Network requests made by tests

A check can run your project's own tests, browser tools and local servers. Those can contact any service your project uses, such as a package registry, a test API or a website. Poochon does not control or record all of these requests. Use synthetic data and test accounts.

## 5. Usage statistics

The plugin sends no usage statistics. The shared client contains an optional usage-sharing feature, and this edition turns it off.

The Poochon website is separate. Its statistics are off unless you turn them on there.

## 6. Remote QI

Some Poochon editions offer Remote QI, a service that designs tests from a short generalized description. This edition turns it off, so no description is sent to Poochon or to any model provider that Poochon uses.

If a later version offers Remote QI in this plugin, this policy will first be updated to say what is sent, who processes it and how long it is kept, and it will need your approval before use.

## Your choices

- To delete local records, delete `~/.poochon`. If you also use Poochon in Codex, this removes those records too.
- To stop all processing by the plugin, disable or uninstall it.
- For questions, write to Jarvis@lynxworks.ai. If you write to us, we receive your address and what you send. Leave out code, credentials and customer data.

Installing or updating the plugin contacts Anthropic or GitHub, which can see normal connection data such as your IP address.

## Children, security and changes

Poochon is a tool for software developers. It is not intended for people under 18. Report security problems privately to Jarvis@lynxworks.ai. If this policy changes, the new version will be published here with a new effective date.
