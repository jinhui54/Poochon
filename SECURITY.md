# Reporting a security issue

Use [private vulnerability reporting](https://github.com/jinhui54/Poochon/security/advisories/new). Please keep details out of public issues and pull requests.

Include the affected version, host, impact and a minimal example with synthetic data. Remove credentials, personal information, project content and private evidence. Do not send a complete QA archive or session log.

For installed clients, check the exact release tag and its manifest. If a digest differs, stop the installation and keep your existing files. Report the version and which file differed.

## Maintainers

Review changes to workflows, public files, nested archives and marketplace pins before approving a run or merging. External contributions run on fresh GitHub-hosted runners with a read-only token. Keep private services, deployment credentials, model calls and release authority out of these checks. Never run a contributor's checkout in a privileged workflow.

Use a pull request and a separate independent QA decision for releases. Upload and verify every asset on a draft before publishing. Correct a published mistake with a new version, retaining the original tag, evidence and previous verified installer.
