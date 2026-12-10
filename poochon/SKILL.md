---
name: poochon
description: Plan and verify engineering delivery with a frozen business acceptance contract, an actual execution slice, independent evidence, exact-version release readiness, and proportionate failure checks. Use on engineering fixes, feature delivery, QA, or release handoffs.
---
# Poochon Engineering Quality

Name the intended user, their job and the observable result. Keep that result intact through implementation, handoff and independent acceptance.

1. Read the receiving project's instructions, pin and profile. Record the current binding and authority for a new task. Keep the frozen pin and acceptance contract for work already in progress.
2. Choose the proportionate path in [workflows](references/workflows.md). Freeze the [business acceptance contract](templates/acceptance.md) before implementation. Include the normal role, result, forbidden side effects, required evidence and a meaningful counterexample.
3. Follow the [delivery gates](references/gates.md) for a real slice, an exact candidate, and any applicable serving readback or business receipt. Separate engineering and experience verdicts when both affect the outcome. Keep actual execution and formal approval as separate records.
4. Follow the ordinary user path through the affected action to a fresh state readback. Reuse valid evidence and fix the earliest failed boundary. Check unresolved side effects before retry. Keep an independent reviewer for the applicable claims.
5. Use the [mission validator](scripts/validate_mission.py) to check delivery-record structure and [execution verifier](scripts/verify_execution.py) to check actual artifacts against independently held pins. A model answer, status declaration or CI result covers only what it observed. Mark missing evidence as unverified.

Use the project's existing authority and permissions for sensitive data, production, external writes or spend. A Skill installation grants none of those permissions. Keep private content out of logs and out of the package.

## Load as needed

- [Product and quality](references/product-and-quality.md) for user acceptance, nested interactions and evidence limits.
- [Harness and architecture](references/harness-and-architecture.md) for dependency discovery, boundaries and evaluation readiness.
- [Organization and release](references/organization-and-release.md) for exact-candidate release and recovery.
- [Project profile](references/project-profile.md) when binding the package to a project.
- [Mission record](templates/mission.json), [acceptance](templates/acceptance.md) and [handover](templates/handover.md) for existing delivery records. [Synthetic example](examples/preview/run_demo.py) exercises failure and repair using local state.
