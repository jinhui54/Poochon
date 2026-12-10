# Handover / escalation / CAPA
Type / mission / from / to / accountable owner / ACK / timestamp:
Base/head/deploy identity / uncommitted changes / file and Work write ownership:
Outcome / evidence / earliest blocker / impact / next action / dependencies / deadline / rollback:
Authority / single decision request:
For incidents: expected vs actual / timeline / confirmed root cause vs hypothesis / detection and escape / CAPA owner + date + closure evidence / next natural mission effectiveness.

## Claim and milestone updates

- CLAIM_ACK records task/run, role and owner, result and acceptance, frozen pin and scopes, concrete steps, dependencies and parallelism, preflight and authority, original ETA, milestones, stop boundary and immediate action.
- Handoff lists candidate/version, dirty write scope, actual result and receipt, next action, deadline and remaining authority. ACK states which scope the recipient accepts. Keep the same task record.
- MISSION_STATUS uses the existing six-part report. Include summary and current gate, scorecard, delta, remaining plan, blockers/ETA and the single sponsor decision or NONE with next checkpoint.
- REPLAN keeps the original ETA and elapsed/blocked time, records the revised range and assumptions, cause, effect and critical path. A blocked attempt leaves the task open with unresolved side effects, recovered state, next owner and event trigger.

At claim and transfer include the goal invariant, scope revision, independently retained BAC digest and pin, completed case receipts, unresolved side effects and the first safe readback. Record the recipient’s ACK of the version and write scope. Resume at the first unmet case after checking permissions, validity and remaining budget.

For OPEN_BLOCKED use the same record: task, owner, exact version, last verified checkpoint, earliest blocker, resume condition and trigger, released slot, uncertain effects, and next authorized independent action. Keep the original ETA and record actual waiting separately. Recovery starts with one authoritative read and reuses still-valid work.
