# AT-R002/I004 — Standalone registry and aggregation admission

2026-12-21. Follow-up to PR #38; issue #13 remains open.

- `experiment_registry.guard_registry` requires the canonical registry filename, lexical root admission, regular single-link database and sidecar paths. `register` and `list_records` no longer resolve aliases away before opening the database; report path and date are admitted before content access.
- `_admit_registry_months` checks the runs table and checks only month-key metadata against the exact development-month allowlist. A mixed or invalid registry fails before selecting any record JSON. This check and record selection share an SQLite transaction. `list_records` also rejects decoded record/row identity, dataset interval or development-stage mismatches before returning results.
- `experiment_aggregation.aggregate` validates the complete range, index and registry paths, every index receipt key/digest and all requested report paths before report access. It repeats path checks before the second report read and final index comparison. Scheduler reuses the same receipt/path validation helpers.
- Eleven new synthetic tests in `tests/test_registry_reader_admission.py`, including trace evidence that no JSON record SELECT occurs for mixed-key registries. Local focused suite: 93 collected, 92 passed, one optional PyArrow round-trip skip. Protected tests unchanged; required CI pending on this commit.

## Scope and limits

Registry metadata admission is not a data seal. A maliciously copied/mislabelled database with valid-looking month keys, SQLite schema manipulation, path races, bind mounts and inconsistent provenance still require independent storage custody, permissions and a separate integrity audit. Decoded record checks can catch inconsistent labels only after reading the admitted record; no guarantee of provenance from labels alone. The canonical filename restriction is deliberate; arbitrary renamed registry files are no longer accepted by the standalone reader. No SQL schema or receipt format changed; implementation fingerprint changes and previous reports/receipts must not be rewritten or blessed. Legacy unnamed replay and other reader families remain to be assessed. No actual restricted market data or reports were opened. No broker, live orders, acquisition or running services touched. No profitability or deployment readiness claim.
