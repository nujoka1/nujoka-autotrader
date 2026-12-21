# AT-R002/I004 — Processing and scheduler path admission

2026-12-21. Follow-up to PR #37, issue #13 remains open.

- `development_boundary.guard_root` refuses traversal and dated partition roots, checks lexical ancestors and named artifacts without resolving aliases, and returns the absolute lexical root. `guard_report` binds the report filename to a development month.
- `process_history.process` admits roots before lock acquisition; checks existing lock artifacts, each monthly partition and its report before processing, and repeats checks before consuming produced manifests.
- `incremental_scheduler.Scheduler` checks roots, index, and (in experiment mode) registry and SQLite sidecar paths; validates development receipt keys and hashes; guards readiness, signatures, and report hashing before and after the worker. Receipt format and fingerprint rules unchanged.
- `history_service.main` checks output root and service-control artifacts before the service lock or watchdog. No service deployed or restarted.
- `tests/test_scheduler_path_admission.py`: eleven synthetic tests. The first local run exposed a mismatch between report-month and partition-directory keys; corrected without modifying existing tests or schemas. Final local focused suite: 67 collected, 66 passed, one PyArrow-dependent skip. Required GitHub warehouse and offline workflows must run on this commit.

## Not a sealed host boundary

Lexical checks and metadata checks cannot rule out malicious substitution after inspection, bind mounts, copied/mislabelled content, or unauthorized direct access. Direct registry readers, aggregators, generic publish/heartbeat functions, the legacy unnamed single-replay path and other alternate entrypoints need separate review. The existing index is not authenticated; the scheduler assumes exclusive cooperative ownership. Report-root filename inventory performed by the existing legacy-report check is metadata only; no restricted payload was accessed for this work. No strategy, threshold, cost or trading logic changed.

The current runtime uses symlinks per operator evidence, so this branch must not be deployed without reviewed storage migration and a new fingerprint-bound output root. Do not rewrite or bless historic receipts. Host identity/custody attestation and independent holdout isolation remain required.
