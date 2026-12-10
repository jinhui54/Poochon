# Organization, release, incident
Logical roles: Sponsor (strategy, product/financial/disclosure authority), Portfolio/Product Lead (priority, contract, coordination), Core Technical Owner (shared architecture), Customer Delivery Owner (expression/UX), Quality Owner (domain assurance), Independent Assurance (independent semantic/E2E), Release Coordinator (single release queue), specialists (bounded work). Roles can be combined except sole self-approval. Current session labels are examples only. One accountable owner per mission, one write owner per file/contract/Work. Delegate execution not approval authority. Separate worktrees, ACK before transfer; record exact base/head, uncommitted changes, ownership, evidence and rollback. Verify actual communication; no claim of continuous monitoring if unavailable. Event-driven READY/BLOCKED/REVIEW_READY/RELEASE_READY/HANDOVER/DECISION_REQUIRED plus useful checkpoints, not constant logs.

Release: final commit→exact SHA CI→approved merge artifact/checks→deploy→actual frontend/API/runtime version readback→smoke→independent product acceptance. One coordination authority, execution may be delegated. Missing authority or time holds release. Customer share separately approved. Do not overwrite history or inflate Native/actual adoption. Scope test feedback to isolated/approved environment.

Incident: L1 5–10m, L2 15–30m, L3 45–90m suggested. Evidence timeline, first loss, why escape, process root causes, impact, CAPA owner/date/verification/closure. Keep MD/ledger, no unnecessary HTML beautification. CAPA closes after original and neutral equivalent regressions plus next natural mission effectiveness; recurrence reopens.


## Delivery and quality measurement

Record actual observations in the existing mission record. Mark unobserved values UNKNOWN. Track applicable high-priority coverage, first-pass independent acceptance, escaped P0, legal authority and versions, model contribution and actual adoption. Preserve failed and undelivered work in the efficiency record.

| Metric | Measurement |
|---|---|
| SOP overhead | Time and, when observable, effort spent on process, coordination and records. Show the denominator when quoting a wall-time share. |
| Time to first working slice | Elapsed time from authorized start to the first real consumer action proven at the applicable target or equivalent. |
| Delivery lead time | Elapsed time from authorized start to independent acceptance. For undelivered work record time to stop. Track send and adoption separately. |
| Rework time | Active work repeated after a failure or invalid decision. Keep the failure reason and distinguish elapsed time from person/agent effort. |
| Blocked time | Duration on the critical path when an unmet dependency prevents progress. Avoid summing concurrent blockers as elapsed time. |
| Sponsor intervention | Actual operation count and active minutes, cause and avoidability. Distinguish necessary commercial/permission decisions from repeat login, configuration, coordination and rework. Record duplicate executions and elapsed waiting separately. |
| Cost per accepted outcome | Total comparable cost, including failed attempts and verification, divided by independently accepted outcomes. If none are accepted, the ratio is undefined. |

Compare matched real missions on quality and efficiency before attributing any improvement. Track dependencies, difficulty and authority changes. Keep original requirements and gates independently checked. Treat targets as hypotheses, never achieved savings.

## Combined release and evidence reuse

Maintain one impact list in the existing release record for the exact candidate. Capture included changes/dependencies, shared surfaces, roles and access, migrations, environment/configuration, inputs, rollback and evidence impact. Use the digest of the existing frozen, non-secret environment/config/migration/input manifest as the candidate context digest if it covers that combination. Keep the implementer responsible for candidate compatibility and regression repair. The current release coordinator owns the single integration and release queue. Ownership transfer requires ACK for exact scope, dirty changes and timing. Keep compatible fixes in one coherent branch/PR and return QA failures to that task. A different owner, authority, risk or rollback boundary can justify a separate batch. A formal data-only delivery can reuse the serving Runtime without a deployment.

Bind every claim to its target version and actual test contract. Reuse evidence only when its producer/consumers, inputs, role, configuration and environment are unchanged or equivalence is justified. Document the decision for each affected seam. An unknown impact requires review before reuse. CI and independent approval must match the exact required candidate. Recheck migration/schema identity and the approved rollback point. For payment releases, preserve orders, valid callbacks, and Billing on rollback. Pause new buying if needed and authorized. Live never uses simulated charges.

When relevant, updates acceptance covers publish, one global count for one event surfaced in two modules, clear on read, independent accounts, and withdrawal/revocation. Payment acceptance covers allowed mode, identity, pricing, signed callbacks, durable original-order state and appropriate Sandbox evidence.

## Recovery and reports

Use the existing issue, mission or checkpoint as task authority. At a material transition record the completed nodes and exact evidence, run/owner, version, dirty scope, first blocker, unresolved side effects, next action and recovery condition. A blocked run remains an open mission. Release the execution slot and safe write scopes at a checkpoint. Preserve the attempt, reservations and history. An external event or changed evidence reopens only the dependent path. Avoid model polling and duplicate dispatch. On restart read actual job/PR/state and output before assuming it failed. Hold unknown side effects pending-authority readback or reconciliation.

Track first-pass G1/G2, regressions after combination, material defects first found by Sponsor, days/time and tokens per accepted delivery, blocked model calls and avoidable PR/deploy/authorization requests. Count time on the critical path once. Keep unpaid and billable usage, failed attempts, cache and reasoning interpretation separate. Record UNKNOWN when measurement is unavailable. Compare like tasks before claiming an improvement.

## Sponsor time and safe activation

Separate essential commercial, financial and permission decisions from avoidable engineering direction and repeated acceptance by Sponsor. Count both categories in minutes per accepted outcome. Compare 3–5 recent comparable missions to 3–5 naturally occurring new missions with the same evidence standard. Track tokens including failed attempts, lead and external wait time, original ETA, first-pass G1/G2 and hard-gate escapes. Report missing values as UNKNOWN and a zero denominator as undefined. Treat projected improvements as hypotheses and report measured results from comparable work.

A task uses the pin it claimed. A handoff transfers that pin, the trusted BAC digest, scope revision and unresolved side effects. New scope or an exclusion needs the existing authority, a new revision and an independently retained freeze. Reuse still-valid evidence and reopen affected cases. Keep a signing receipt, an actual payment, customer delivery and fulfillment as separate facts. External actions follow the receiving project's authorization.
