# Delivery gates

## G0 · Ready to Build

Reproduce the actual entry, serving version, role, data shape and user action. Capture the first failing boundary, spec and source manifest, owner, reuse, affected paths and dependency preflight. Distinguish reproduced, hypothesized, undeployed and unverified. Freeze the goal invariant, non-goals, all applicable business cases, scope revision, pin and rollback before implementation. The existing trusted record or independent authority retains the expected digest. A high-risk first slice gets a targeted coverage challenge before expansion. Resolve missing persona, prerequisites, ordinary entry, observable outcome and failure/recovery at G0. For a high-risk core journey, challenge that coverage before implementation. For UI or UX work, freeze the [product judgment](product-and-quality.md#product-judgment-and-outcome-ownership) and how each acceptance dimension will be observed. Audit high-risk work read-only first. Routine authorized execution needs no second approval.

## G1 · Intermediate Product Fidelity

Run the actual entry → data → consumer on the riskiest slice and an applicable negative. Use the real shape or prove the controlled equivalent. Target the first runnable slice by about 30% of the planned effort. For complex UI, 45–60 minutes is a planning checkpoint, not a deadline. Record the actual outcome and version before expanding the pattern.

Independent blind read is required for multi-module UI, shared Readers, core customer journeys, payment conversion and complex Harness integrations. The developer first exercises the real path, then the independent reviewer follows the ordinary user prompt and entry without reading the developer's conclusions. Use the [product checks](product-and-quality.md). For small local repairs, independent APIs or documentation, freeze risk tailoring and its reason at G0. Keep applicable technical and safety checks and a real slice for a production route.

Exercise the affected user flow past its entry and into the working states. Record developer evidence and the independent verdict against the same commit or diff digest, role, data shape and task. A failing/blocked required G1 holds expansion of the affected pattern. Continue diagnosis and authorized independent paths. If the required reviewer is unavailable, mark the gate blocked and release the safe slot. Sponsor acceptance does not replace baseline QA. G1 PASS proves the slice.

## G2 · Combined Release Acceptance

The release owner freezes the final combined candidate after reconciling all changes that touch the journey. Bind base, final SHA and tree, migration/config/environment, approved access and input scope. Compare across shared components, dependencies and rollback boundaries. Single PR passes are evidence for those PRs. See [combined release and evidence reuse](organization-and-release.md).

Before handoff, the developer completes and critiques the affected journey as the intended user. Independent assurance sets its own business-outcome checks and exercises that exact candidate. Cover every applicable requirement and negative case, persistence and authorized roles. For UI, apply [interaction state coverage](product-and-quality.md#interaction-state-coverage) across the supported viewport sizes, keyboard and language. Record separate Engineering / Functional and Product Experience verdicts. Both must pass for G2. Run required CI on the exact final SHA. Verify release approval and merge/deploy identity separately. Any difference that affects a check invalidates that check. Freeze and recheck affected paths, with final SHA CI kept exact.

## G3 · Deployed Product Acceptance

Verify the deployed services and client and active configuration, account/mode and migration identity against the approved merge/deploy artifact. From the normal authorized customer-equivalent role, cold open, act, persist, revisit and exercise denied access as applicable. Independent assurance records the actual verdict. For a UI release, bind the two acceptance verdicts to the authorized serving readback, retaining unaffected candidate evidence where valid. Confirm affected behavior in the actual environment. Missing deployment or identity evidence stays NOT_VERIFIED or BLOCKED as appropriate. Use authorized neutral private test data for test writes and Sandbox for test transactions. Record engineering readiness, send authorization, actual send, adoption and payment separately.

## G4 · Business closure where promised

Freeze a G4 case in the same BAC when the promised outcome includes actual delivery or receipt. Verify what the intended lawful recipient obtained, the correct Work/order version, ordinary download and revisit as applicable, and independent confirmation. Bind the delivery receipt and the approved serving snapshot. Mark the business outcome open when receipt or access is pending even if G3 passed. A Test receipt can close a frozen Sandbox objective. A Live result needs its own authorized actual outcome. For release-only or diagnostic work, record why actual delivery is outside the frozen scope. G4 does not grant permission to issue, send, buy or broaden access.

## UI completion

Every UI-affecting task needs both acceptance verdicts to be PASS on the agreed deliverable and state scope before DONE. Apply them inside the existing gates and acceptance record. For a workstream without a production release, require both verdicts at its approved target and disclose the limits of a design, local or preview result. Scale the checks to the change. G1 risk tailoring affects the early check only. A failed, blocked, missing or unverified axis holds completion, even with green CI. Use [the two criteria](product-and-quality.md#ui-acceptance-verdicts).

## Business case decisions

At each checkpoint compare the user outcome to the frozen cases due there. Record separate functional and product experience/business journey findings, with the applicable evidence or an explicit scope basis. G0 checks whether the proposed cases could expose a false delivery claim. G1 exercises the riskiest end-to-end case and its failure. G2 judges the complete applicable combination and G3 the actual authorized serving path. A case first due at G3 stays open through G2. Use the [acceptance contract](../templates/acceptance.md) for fields and result meanings.

A known absent prerequisite blocks its positive path. When all prerequisites exist but the user cannot complete the action, record FAIL. An unexecuted inner interaction is NOT RUN. Keep any legitimate technical delivery (such as disabling new purchases while preserving prior orders) separately authorized and scoped. It cannot satisfy a purchase or fulfillment case. The independent challenger may reject a green implementation by demonstrating a broken business invariant.

## Evidence and routing

For every applicable gate retain requirement ID and spec clause, candidate/environment/role/data shape, ordinary action, actual result, negative case and evidence locator. No hidden exclusions. Exclusion of an applicable requirement requires the existing authority's decision. A screenshot, green CI or HTTP success covers its observed layer. It cannot establish an independent consumer verdict. P0/P1 hard-gate defects return to the original task immediately. Collect P2/P3 for batch handling. Keep defect severity distinct from business priority and respect frozen criteria. Use the existing records and [acceptance template](../templates/acceptance.md).
