# AT-I017 Integrated acceptance

Offline synthetic fixtures only. No broker, market holdout, or live authorization.
AT-I016 remains unqualified; its calibration is independent of this work.

## Required evidence
- A single chronological scenario runner must connect decision, risk, execution,
  reconciliation, monitoring and supervisor boundaries through typed adapters.
- Every scenario records input identity, source revision, ordered transitions,
  persisted halt reason, exposure state and recovery result.
- Unknown exposure is not flat. No synthetic close request is emitted until
  reconciliation establishes the exposure; late fills must remain accounted for.
- Restart defaults to halted, including after process termination.
- Missing supervisor, stale quote, crossed quote, feed freeze, duplicate/conflicting
  event, disk failure and journal corruption each deny new exposure.
- Exact duplicate events are idempotent; conflicting duplicates halt.
- Unqualified drift references cannot grant admission or clear a halt.
- Tests must distinguish simulated broker behavior from actual broker evidence.

## Acceptance
Each fault has an explicit expected transition and independently checked persisted
state. Any missing adapter, unimplemented transition, skipped required scenario,
or unexpected exception is incomplete, not a pass. No real orders are permitted.
Do not modify the running local acquisition or research checkout.

## Known gaps to resolve
Existing fixture stores and supervisors are not a unified execution runtime.
Late fills during unknown/closing states require explicit accounting.
Physical durability and real broker reconciliation remain separate gates.
