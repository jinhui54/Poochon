# Product design and assurance
Start with real user problem and commercial hypothesis, then journey including failure and revisit, capability, IA/UI, domain/data/authority, acceptance, freeze. New capability can use four artifacts (spec, interactive UI, data/authority, acceptance) or one combined; known bugs reference existing clauses only. Actual prototype interaction, not just HTML reading. No arbitrary new tabs or fixed card counts.

Preserve the relationship between original input, the authoritative record and the user-facing output. Keep important conditions, units, alternatives, negative cases and unknowns visible. Verify the actual current asset and its access scope where relevant. For regulated decisions or external operations consult the project's own rules and authority. Keep proposed, accepted, executed and independently verified outcomes separate.

## Blind read and real transitions

Use a normal user task and the intended role against the actual first runnable slice. Give the reviewer the candidate identity, allowed entry, role and scenario. Let them discover what's visible and report their own conclusion before seeing the author's diagnosis. The developer verifies the same path first and records their evidence separately.

- First read, about 30 seconds where applicable. Can the user explain the product, proposed direction and why, current stage and their next action without internal context?
- First screen and full page on desktop and mobile. Keep the primary result visible, reduce repeated navigation and duplicate body copy, and preserve key limitations in the visible flow. Inspect actual images, status, layout, controls and follow-up, including small and narrow states.
- Cold open, switch to another module and return, then refresh. Check actual role, visible state, project summary, version, persisted data and same-version export. A previous selection must not rewrite the project summary.
- Exercise applicable empty, partial, multi-item, language and unavailable-permissions cases. Assess administrator behavior separately from ordinary or unauthorized access. Verify actual negative access before claiming leakage or safety. Diagnose display/config/deploy/authority evidence separately.

## Product judgment and outcome ownership

The accountable developer owns an outcome the intended user can achieve in the product. In the existing CLAIM_ACK or G0, state the actual user and job, frequent versus occasional actions, complexity the system should absorb, whether the existing implementation fits each layer, and the observable experience to accept. A short statement is enough for a small change. Use the approved PRD as the baseline and inspect the whole affected flow for defects it does not enumerate. Preserve approved intent and constraints. Fix obvious low-risk quality issues that affect the agreed outcome as part of the same task. Substantial product trade-offs or changes to authority, cost, data or architecture follow the existing approval rules.

Assess reuse at four layers: business capability, data/authority contract, component and product expression. Reuse each layer where it fits the job. Keep the formal contract and controls. A useful underlying capability may need a different user-facing presentation. Use the user's language and present the common action directly. Keep raw payloads, signing files, system terms and engineering forms in the technical flow unless the intended role needs them for the job. Disclose essential safeguards and conditions through the normal experience.

## Interaction state coverage

Before handing off, the developer completes the relevant workflow as the intended user. Exercise default, open and nested expanded states, input, loading, success, failure, cancellation, authorized and denied roles, and mobile where affected. Include refresh or return where state persists. Open the actual control pane and complete the action when permitted. Use a lawful equivalent for side-effecting tests. Choose states by impact, preserve existing proof where valid, and fix visible defects before handoff. Retain a short record of actual actions, observed result and unverified edges.

Independent assurance chooses its own scenarios from the business goal, user roles and changed states. It can use developer evidence and test lists as inputs. It must exercise the affected workflow in the authorized role, including important controls past the entry, and can return material experience defects. A blocked or unvisited state cannot count as accepted. Keep existing independent blind-read rules.

## UI acceptance verdicts

| Verdict | What to verify |
| --- | --- |
| Engineering / Functional Acceptance | Intended normal and failure outcomes, API behavior where applicable, version and data consistency across save and cold read, allowed and denied roles, applicable tests. |
| Product Experience Acceptance | The user can understand the result and next action, complete the job with reasonable effort and recover from failure. Visual hierarchy, legibility and interaction fit the role and screen. The normal flow absorbs implementation complexity and meets the approved commercial delivery standard. |

Use distinct verdicts and evidence of real behavior for the same approved target. Review what the user sees inside the flow as well as the entry. Test scope can be small for a minor change. Both verdicts must be PASS for DONE. For a proposal-only task assess expected behavior and the actual proposal or prototype at its frozen target. Record what still needs live validation.

## Independent challenge

Given the frozen goal, intended role, version and normal entry, first ask what a user could still be unable to do if the developer’s checks all passed. Run that counterexample on the authorized target. Follow a nested control through its actual operation and return, or a first visit through eligibility, the decision and its durable result. A correct empty state for an ineligible user does not demonstrate success for an eligible user. Record the missed expectation and earliest observable failure. The developer owns the repair and the independent reviewer revisits the affected evidence.
