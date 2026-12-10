# Poochon Developer Preview v0.1.0

[public-assets.txt](public-assets.txt) lists the distribution files. The root `LICENSE` contains the license terms.

## Reproducing the release checks

1. Clone the `v0.1.0` tag and compare the checked-out commit and tree against the release record.
2. Follow the [README](README.md) to run the tests, install the Skill in a separate project and reproduce the baseline failure and repaired pass.
3. Keep independently observed proof digests and verify the version and case. Check that missing evidence, an altered receipt, a wrong version and a severe failure each produce a nonzero result.
4. Compare the tracked files with the published asset list and the release checksums.

The preview uses Git and the Python standard library. The synthetic example runs without model credentials or connections to external business systems. Project-specific contracts, approvals and evidence stay with the project.
