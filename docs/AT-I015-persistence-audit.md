# Persistence audit

Reviewed stand_down_baselines.py, stand_down_observations.py, supervisor_interlock.py and risk_receipt.py at the AT-I014 baseline.

- Equity baseline is caller supplied; qualify checks only adjacent observations. Neither proves continuity. Persist initial frozen configuration and replay typed events, with separate equity and cost sequence namespaces and durable unique execution IDs.
- Preserve the maximum historical equity even on UTC rollover. Require explicit rollover evidence; reject skipped days rather than infer a baseline. Do not allow caller replacement of the peak.
- Decimal amount bounds previously used ambient-context abs(); use copy_abs(). Canonical encoding must not round.
- Reuse canonical coefficient/exponent serialization semantics from risk_receipt, but validate typed decoded records and exact canonical roundtrip. Hashes are content identifiers, not authentication.
- Existing halt is first-reason-only, deny-only, separate from monitoring history. Persist halt before opening monitoring state. Do not claim atomicity across SQLite and halt.json; any missing or invalid latch denies.
- Proposed store: explicit create versus recover, exclusive writer lock, bounded event count and payload size, SQLite FULL synchronous transactions, unique stream/sequence and execution identity, replay against materialized state. Never silently recreate missing history. Exact duplicate replay does not advance state; conflict is a fault.
- Existing lock and filesystem trust limitations remain; hostile same-user tampering is not solved. No broker dispatch, no rearm, no live acceptance.

Audit scope is the four named modules; storage implementation and fault testing remain pending.
