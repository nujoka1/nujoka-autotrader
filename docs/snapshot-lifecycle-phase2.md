# AT-R002 Phase 2 — Frozen synthetic inventory

Phase 1 is retained in branch history and documented in
`snapshot-lifecycle-phase1.md`. Phase 2 changes the new synthetic API:
call `Lifecycle.begin(plan)` instead of constructing an unbound Lifecycle.
Existing Phase 1 tests retain their assertions with fixtures adapted to the
required plan binding. No pre-existing repository tests are modified.

Construct the plan separately from observations using
`SnapshotPlan.from_inventory(rows)` with exact month, expected_sha256 and
expected_bytes fields. Each plan covers one aggregate artifact per explicitly
listed development month; the nonempty tuple must be ordered and unique.
It may describe a bounded synthetic subset, not necessarily all 97 development
months. The versioned, domain-labelled canonical JSON is SHA256-fingerprinted.
Plan data is copied into frozen entries, not retained as mutable containers.
The plan cannot be replaced via the lifecycle transition API.

Every state after begin retains the original plan and fingerprint. Verification
requires exact ordered inventory equality with the plan, including every
expected, staged and before/after source SHA256 and expected byte count.
The submitted plan fingerprint must equal the bound plan. Publication validates
both the stored canonical verification evidence and fresh matching observations.
An incomplete inventory cannot pass by asserting inventory_complete=true.
Invalid or inconsistent records report BLOCKED and explicitly deny authorization.
Recovery classification remains conservative and observation-only.

These are synthetic logical assertions, not filesystem operations. Hashes are
compared, not computed from source files. A digest is consistency evidence, not
authentication: a caller able to fabricate the whole in-memory plan, record and
matching evidence can fabricate a synthetic state. There is no trusted durable
record, independently approved expected plan, signature, persistence, or OS
isolation boundary here. Caller-supplied permission/storage flags are not actual
probes. Do not connect this model to historical readers or authorization.

Subsequent stages must implement separately approved inventory provenance,
actual byte/permission/storage checks, exclusive staging and writer locking,
durable no-overwrite publication, interruption recovery, and independent
custody/isolation evidence. No historical data or trading is authorized.
