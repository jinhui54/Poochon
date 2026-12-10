# Neutral regression scenarios

- A support routing rule moves open review requests to a manual queue. Preserve ordinary and closed requests and prove the saved state after a fresh read. See the [executable preview](preview/run_demo.py).
- An approved settings update targets one record. The developer ran a happy-path test. Exercise the wrong role, wrong scope, duplicate attempt, and the real nested operation.
- A candidate changed after CI. Keep the evidence for the prior candidate and rerun the affected assertions on the approved exact commit and tree. An independent reviewer checks the final artifact.
- A timed-out write left an unknown outcome. Reconcile the original operation via its durable receipt and normal state reader before retry. A retry that risks a duplicate effect requires resolution.
- An input references a missing source. A plausible answer cannot prove that the source was supplied or read. Check the actual execution inputs before treating the result as verified.
