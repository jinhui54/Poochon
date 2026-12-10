# Business Acceptance Contract (BAC)

Use the existing mission and requirements. At claim record who must achieve which observable outcome, who can authorize scope changes, and where the independent frozen digest is held. A small fix can have one case and a proportionate negative. Keep private inputs in their approved store. The machine-readable production record is [mission.json](mission.json).

## At G0 · freeze expectations

For each case bind a stable ID, requirement/source clause, priority, applicable gates, hard-gate status, real role/data shape, initial conditions and ordinary entry. State the environment/mode, each action with an observable expectation, a failure/recovery case, invariants, permitted evidence at each stage and the author and independent reviewer. The challenger checks whether a key user could still fail even if every proposed case passed. Resolve coverage before high-risk implementation.

Example: a support operator applies an approved routing policy. The two in-scope open request types reach the review queue, closed and unrelated requests retain their state, and an unauthorized attempt changes nothing. Freeze the actual state readback and what counts as a failed action before writing the policy.

Keep expectations separate from observed outcomes. Record the external digest of the definitions in the existing approval/acceptance record before implementation. A digest printed by the checker is only a proposal for review. A change to scope, threshold, applicability, or hard-gate status needs the appropriate decision and a new retained revision. An N/A exclusion needs a concrete frozen basis and current, scoped authority.

## At verification · record what happened

| Stage and target | What to verify |
|---|---|
| G0 · baseline | Actual entry/role, first loss, full path and permissions, independent coverage challenge appropriate to risk, original ETA and trusted freeze. |
| G1 · actual slice | Self-test, role/data readback, required independent blind read on the same version, an actual counterexample and result. |
| G2 · combined candidate | Actions and step outcomes on the approved final SHA/tree/context, exact CI, independent final candidate check and rollback. |
| G3 · approved production | Actual serving/configuration, ordinary lawful role, cold use and persistence/denial. Respect the approved commercial boundary. |
| G4 · promised business outcome | If frozen in the BAC, actual authorized recipient, same version/order, receipt, download/revisit as applicable, and independent verdict. Otherwise G4 is N/A with scope basis. |

For each due case record role, data reference, version, environment/mode, actual actions and observations, evidence level and locator, time, executor, independent verdict and target. PASS requires every due expectation observed within its permitted evidence. FAIL means a tested expectation was violated. BLOCKED means a required prerequisite is absent; record owner and recovery condition. NOT RUN or NOT_VERIFIED leaves the case open. A missing mandatory receipt holds its gate.

Record separate Engineering / Functional and Product Experience / Business Journey decisions. For UI the actual two verdicts live in the existing G2/G3 `ui_acceptance` fields with exact target references. At G1 the developer and independent reviewer exercise affected nested states. Both axes must pass at the agreed final target. The external checker compares declared evidence, scope and identity fields. The reviewer inspects underlying sources, actual behavior, valid authorization and role independence.

### Machine-readable placement

Each `requirements[]` item is a single case. Preserve its ID across stages. Treat `allowed_evidence` as explicit gate/level/mode combinations. The final applicable case stage must match its `environment_mode` (FIXTURE, SANDBOX or LIVE). A technical release still needs its own in-scope outcome at G2 and G3. Record observations under `bac_results[gate][case_id]`. Use the stage’s slice reference, combined head/tree/context, or actual serving receipt. Fill one precondition observation per frozen ID and one observation per ordered step. For a scoped exclusion, record the authority reference, scope revision and any validity limit from the actual decision. Never invent an expiry or approval. Bind the review to the same target and scope revision. The [neutral executable example](../tests/test_bac.py) shows a completed declaration and the rejected mutations. Test fixture content supplies no real payment, production or sign-off evidence.

For G4 add a case containing `G4` to its frozen `applicable_gates`. Under that case result attach the approved `serving_readback_ref` and a separate business `receipt_ref`. The same serving ref binds the evidence version and independent review. The scoped result needs actual recipient evidence in its frozen mode. `DONE` and `DELIVERED` require all applicable G4 cases to pass if present in the trusted contract.
