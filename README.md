# Poochon

**AI-native Continuous Quality Engineering**

*Trust the work, not the promise.*

Poochon Developer Preview v0.1.0 helps teams using coding agents verify that a change meets its business acceptance contract. Define the expected outcome, exercise the ordinary workflow, and compare saved state with agreed checks. Replay those checks to reduce repeated manual review and focus reviewer time on decisions that need it.

## Quick start

Use Git and Python 3.10 or later.

```sh
git clone --branch v0.1.0 --depth 1 https://github.com/jinhui54/Poochon.git
cd Poochon
git rev-parse HEAD 'HEAD^{tree}'
python3 -B -m unittest discover -s poochon/tests
poochon_demo_parent=$(mktemp -d)
python3 -B poochon/examples/preview/run_demo.py --out-dir "$poochon_demo_parent/run"
```

The demo creates synthetic support requests, runs two versions of a routing policy, reads back the saved state and records each business check. The baseline reports `FAIL` because it sends an eligible open access request to manual handling. The repaired version reports `PASS` because it routes both eligible request types correctly and preserves unrelated and closed requests. The output directory contains each run's input, saved state, verdict and proof, plus `compare.json` with both outcomes. After cloning, these steps run locally without a model or external service.

## Verify the evidence

For an independent verdict, obtain the expected proof SHA-256, commit, tree, and case ID from the reviewer who reproduced the run or verified its original readback. A producer-provided digest is useful for transport. It does not establish custody. Use the verifier on the output directory without changing the trust values.

```sh
python3 -B poochon/scripts/verify_execution.py \
  --proof PATH_TO_PROOF_JSON \
  --proof-sha256 INDEPENDENT_PROOF_SHA256 \
  --expected-commit REVIEWED_COMMIT \
  --expected-tree REVIEWED_TREE \
  --case-id SUPPORT-ROUTE-01
```

Exit 0 means a verified pass. Exit 1 means the proof matched but its assessment did not pass. Exit 2 means proof verification failed. The verifier checks the supplied independent pin, links, versions and observations. The reviewer establishes whether the run and observations are genuinely theirs. This preview has execution evidence for its synthetic task. For your own workflows, you supply the approved entry, business checks, actual state readback, and trusted evidence.

## Project-level Skill installation

Install the project-level Skill named `poochon`. First obtain the exact reviewed commit and tree. The following example assumes the preview checkout is separate from the receiving project and that the destination Skill does not exist. Stop on any failed command. Review an existing installation or pin through the receiving project's normal upgrade procedure.

```sh
(
set -eu
pinned_commit=REVIEWED_COMMIT
pinned_tree=REVIEWED_TREE
source_repo=/absolute/path/to/Poochon
target_repo=/absolute/path/to/your/project
test "$(git -C "$source_repo" rev-parse "$pinned_commit^{tree}")" = "$pinned_tree"
test ! -e "$target_repo/.agents/skills/poochon"
test ! -L "$target_repo/.agents/skills/poochon"
poochon_install_tmp=$(mktemp -d)
git -C "$source_repo" archive "$pinned_commit" poochon > "$poochon_install_tmp/skill.tar"
tar -xf "$poochon_install_tmp/skill.tar" -C "$poochon_install_tmp"
mkdir -p "$target_repo/.agents/skills"
mv "$poochon_install_tmp/poochon" "$target_repo/.agents/skills/"
)
```

Open a fresh Codex session in the receiving project and look for `poochon` in the Skill picker. Keep the repository URL, exact commit and tree with your project's existing pin and review records. Use your project's usual rollback if you upgrade a pin. [Codex Skill guide](https://learn.chatgpt.com/docs/build-skills)

Use the existing [BAC template](poochon/templates/acceptance.md) and [mission validator](poochon/README.md) to define outcomes and check the structure of delivery records. Choose independent checks that use the ordinary actor and state readback for your workflow.

To exercise just the mission structure validator on the bundled G0 record, use its fixed synthetic digest. For a real project, keep that digest in the authorized approver's record.

```sh
python3 -B poochon/scripts/validate_mission.py \
  poochon/examples/preview-mission.json \
  --gate G0 --harness-version 2.0 --ui-impact NO_UI \
  --frozen-digest 03887f6f0ab035487b1d64fac562ecf8da799ca1c0b1e7b6e4b5eaa5235ba69a
```

This checks the shape and frozen content of the example only. The Quick Start above produces separate execution evidence.

## Preview scope

The Skill, BAC and verifier run alongside your tools. The demo uses only Git, the Python standard library and local synthetic data. No model credentials are needed. The preview does not decide general business correctness, authenticate reviewer identity by itself, or control a release system. Project data, permissions, policy and actual approval remain with the project.
