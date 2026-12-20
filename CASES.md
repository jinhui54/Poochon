# Three ways to check “done”

The first two cases summarize local engineering observations with identifying details removed. The third is a practice scenario. They illustrate acceptance checks you can adapt to a project you control. None is a production result, customer endorsement or claim that the preview performs these checks unattended.

## 1. Can an old account put a link back on screen?

**The promise**
When someone switches accounts, every account-specific link belongs to the active account. The promise starts at the switch, including the time spent waiting for a response.

**Why a quick check can miss it**
A dashboard may clear its cards and still show an old link elsewhere. If every request finishes in order, a refresh can make the problem disappear.

**Try to disprove it**

1. Give two synthetic accounts different destinations. Open A and hold a response for A.
2. Switch to B. Inspect the links during loading and after B’s response arrives.
3. Release A’s response last. Check every destination again. Repeat with a late error and a fresh load of B.

**Local observation**
A check found a previous account’s link still present after its cards had cleared. A later local check confirmed the stale link was gone on the repaired path. The screen alone cannot tell you whether the server would let B open the old destination.

**Evidence to keep**
Record the order of requests and account changes, plus the links at each step. Test server access separately with authorized synthetic accounts.

## 2. Can a buyer reserve an order at a price they never accepted?

**The promise**
The order must match the amount, currency and promotion the buyer accepted. If the offer changes, the buyer gets a new choice before any order or payment session is created.

**Why a quick check can miss it**
The same promotion code can stay visible while its discount changes. Entering the code and checking the initial total exercises only the first half of the transaction.

**Try to disprove it**

1. In a local checkout with a payment simulator, accept an offer. Keep the original confirmation.
2. Change the discount behind the same code before reserving the order. Submit the old confirmation, then try one with the accepted price missing.
3. Inspect the order count and payment simulator calls after each attempt. Accept the revised offer explicitly and try again.

**Local observation**
An independent check found that an old confirmation could reserve an order at a changed amount. After the repair, the stale and missing confirmations were rejected before either side effect. Explicitly accepting the revised price allowed checkout to proceed. No real payment was made.

**Evidence to keep**
Compare the accepted terms, response, order count and simulated payment requests. A warning in the browser cannot establish that the server made zero reservations.

## 3. Does a retry settle the same work twice?

**Practice scenario only**
A job reserves its maximum allowance, performs some work, then fails before returning a result. The worker restarts. Should the reservation disappear, stay in place or become a charge?

**The promise**
A failed job can still consume resources. When trustworthy usage and the applicable price are available, settle the measured cost once and release only the unused balance. When the cost is unknown, keep the reservation visible pending reconciliation.

**Try to disprove it**

1. In an isolated ledger, reserve 100 fictional units. Record trusted usage worth 30 units and interrupt the worker before settlement.
2. Restart, deliver the same completion twice and read the ledger from a fresh session.
3. Repeat with a separate job whose usage is missing. Keep the jobs and their balances distinct.

**Expected result**
The first job still shows a failed business outcome, with 30 units settled once and 70 released. The second retains its full reservation until the missing evidence arrives. A retry must never create a second debit.

**Evidence to keep**
Capture the original reservation, trusted usage or its absence, both retry results and the final independent ledger read. These numbers are illustrative. This scenario has no reported execution result.

[Back to Poochon](README.md) · [Sample report](sample-report.html)
