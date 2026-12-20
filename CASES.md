# Three independent acceptance checks

## A confirmed checkout price changed

The buyer approved $29. The price changed to $39 under the same code. An independent reviewer reproduced the mismatch against a local database and a payment stub. On the repaired path a stale or missing confirmation returned 409 before any order or checkout session. Acceptance of the new amount allowed the next step. No live payment was verified.

[Deidentified test record](https://poochon.lynxworks.ai/checkout.html)

## A question made the current summary disappear

The coding agent found that an ordinary question changed the status of existing work and hid its summary. The underlying revision survived. A local browser and database retest distinguished read-only discussion from an explicit change request. Real model answer quality stayed open.

[Deidentified test record](https://poochon.lynxworks.ai/work.html)

## Display rounding triggered a rebate

1,949 and 1,950 returns out of 2,000 both display as 97.5%. Only the second qualifies. A controlled regression replay exposed a $136.43 error. Three of four checks matched before the fix, all four after it. These were synthetic inputs.

[Observed values](https://poochon.lynxworks.ai/rebate-evidence.html) · [Interactive example](https://poochon.lynxworks.ai/#demo)

The public case pages show the scope and evidence for each check.

[Try a change in your project](INSTALL.md)
