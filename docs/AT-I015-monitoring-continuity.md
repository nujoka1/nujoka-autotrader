# AT-I015 — Durable monitoring continuity

Base: AT-I014 50a8ff8092a0b9244ed1689839c2e008f182aea4; verified PR jobs 155645027986 (525 passed, 9 skipped), 155645027879 and 155645027733 (534 passed each). Offline only.

## Acceptance contract

1. Audit baseline and observation serialization, ownership, sequence semantics and existing safety latch. Fix type and chronology defects before integration.
2. Define versioned canonical records for account identity, frozen policy and baseline, last accepted sequence, equity peak and UTC day baseline. No implicit initialization on recovery. Reject unverified cash flows and baseline replacement; rollover requires explicit qualified evidence.
3. Use a separate bounded transactional monitoring store, not a second exposure ledger. Single writer, atomic observation/state update, durable uniqueness of execution IDs, conflict detection and exact duplicate replay. Bind state to policy and baseline digests. No silent reset, eviction or rearm.
4. Recover halted; validate schema and replay consistency; missing, corrupt or contradictory history is inconclusive. Preserve first halt reason. Storage failure cannot authorize trading.
5. Test peak continuity, rollover, nonconsecutive duplicates, conflicting payloads, policy mismatch, transaction rollback, independent process restart and forced termination. Bound resource usage and report exhaustion.
6. Verify exact revision in all three CI environments. Document limitations and retain draft status.

## Scope limits

No broker, dispatch, flattening, live credentials, restricted data or acquisition changes. Hashes establish content identity, not authenticity. Synthetic continuity does not prove actual account state. Statistical calibration remains separate. Existing AT-I013 parser encoding and filesystem trust limitations remain open. No live readiness claim.
