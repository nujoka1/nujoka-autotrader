# AT-R002 / AT-I004 — Direct partition-reader admission

2026-12-21; issue #13 remains open.

## Change and evidence

- `development_boundary.guard_paths` and the transitional legacy guard reject symlink ancestors and artifacts using lexical `lstat`, and reject existing nonregular or multiply-linked payloads. Missing artifacts remain permitted for first publication; this is not a provenance test.
- `warehouse.convert`, `candle_store.build`, and `calendar_audit.audit_month` require a complete development month and guard source and destination paths before their manifest or price reads. Reusing a warehouse partition also checks its manifest month before hashing payloads.
- New `tests/test_partition_reader_admission.py`: nine synthetic regression tests including named date mismatches, partial intervals, ancestor/file symlinks, hardlinks, nonregular files, each source/destination payload, valid admission and warehouse reuse date mismatch.
- Focused local run: 51 tests collected, 50 passed, one skipped (optional PyArrow unavailable). Existing protected tests unmodified. Required warehouse CI remains necessary.

## Remaining blockers and deployment implications

Application-level path checks are not a filesystem sandbox. Concurrent path replacement (TOCTOU), mount aliases, copied or mislabelled data and unrestricted alternate readers require independent custody and OS permissions. The legacy unnamed single-replay entry point can still read one manifest before its date is known; its protected compatibility test expressly allows this. Migration requires reviewed caller and protected-test changes. Processing and scheduler root resolution, report admission, low-level readers and acquisition paths are not comprehensively addressed by this increment. No real restricted payload or report was inspected.

Existing deployments using symlinked raw partitions must not adopt these stricter checks without a separate, reviewed storage migration. The running acquisition and research service remain untouched. Source fingerprints change; do not bless or overwrite previous reports or scheduler receipts under the new implementation. No strategy, risk limit, cost, broker, or order logic was changed. No claim of profitability, sealed holdout, or production readiness.
