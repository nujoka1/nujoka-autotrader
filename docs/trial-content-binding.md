# AT-R003 — synthetic content-bound trial receipts

Status: synthetic engineering increment, not research qualification or deployment approval.
Base: draft PR #43, bb7f27f71abeaade7d0e78192a7d48bcc478215a.

## Contract

`autotrader/trial_binding.py::evaluate_bound_fixture` accepts a bounded immutable tuple
of explicit synthetic RoundTrip values, never an arbitrary producer or input filename.
After date and root admission, it derives the candidate configuration from the existing
proposed candidate set, fingerprints canonical ordered synthetic inputs, hashes the
explicit source-file manifest (nine fixed package files), records Python implementation
and version, and hashes the fixed calculation protocol. The protocol uses a private
Decimal context, seed 0 and no randomness. It is an accounting/diagnostic harness,
not a strategy backtest. The declared Git SHA is a caller claim, not verified Git
provenance. File hashes describe on-disk bytes, not guaranteed imported bytecode.
The manifest covers named test-path implementation files, not the entire transitive
dependency graph, interpreter binary, OS or environment. No market data is accessed.

`trial_registry.py::validate_spec` accepts the original receipt or the explicit bound
schema and validates its internal identities. The full binding is persisted in the
append-only receipt before calculation; it is detached from caller-owned dictionaries.
`synthetic_trial.py::evaluate_fixture` rejects bound receipts, preserving the original
unbound API only for compatibility. All existing receipt tables remain version 1;
bound receipts are an explicit opt-in schema extension and old software will reject
them. Do not alter existing databases for this increment or retroactively register runs.

`trial_registry.py::finish_trial` checks the bound report for a completed outcome.
`trial_binding.py::verify_bound_report` admits the filename derived from the trial ID,
checks bounded single-link regular file bytes against the supplied SHA-256, rejects
duplicate JSON keys, checks current named source fingerprints and interpreter, and
recomputes the report using the registered input fingerprint and fixed protocol.
The publisher supplies the expected hash of the serialized output, rather than
hashing whatever file happens to be present. A failed publication/check leaves the
receipt pending. `verify_completed_fixture` retrieves the receipt/outcome through
`trial_registry.py::read_trial`, a read-only metadata-admitted snapshot, then
independently checks and replays the artifact. It never repairs or reruns a producer.

Reports carry explicit synthetic input values and calculated outcomes; never
supply actual historical records. No strategy or trading authorization is granted.
Maximum 4096 synthetic trades and 8 MiB report. Decimal precision and scientific
notation are fixed independently of the caller's Decimal context.

## Local evidence

Python 3.12.16, focused isolated source/test mirror:
`PYTHONDONTWRITEBYTECODE=1 python -B -m unittest discover -s tests -p 'test_*.py' -q`
206 collected, 205 passed, 1 optional PyArrow skip. 19 new tests, existing protected
tests unchanged; GitHub workflows must confirm the exact draft commit.

New test functions in tests/test_trial_content_binding.py::TrialContentBindingTests:
- test_receipt_precedes_calculation_and_byte_hash_pins_report
- test_exact_bytes_tamper_even_when_json_equivalent_fails
- test_input_change_changes_fingerprint_and_duplicate_attempt_is_rejected
- test_decimal_context_is_deterministic
- test_scientific_notation_uses_fixed_capitals
- test_invalid_date_rejected_before_input_or_source_reads
- test_callback_and_mutable_iterable_are_rejected_without_calling
- test_nonfinite_and_oversized_fixture_rejected_before_registration
- test_invalid_revision_and_cash_exposure_rejected
- test_legacy_runner_cannot_execute_bound_receipt
- test_binding_identity_tamper_rejected_before_registration
- test_direct_completion_requires_published_matching_bytes
- test_publication_mutation_leaves_pending
- test_forged_report_digest_is_not_sufficient_for_completion
- test_changed_source_or_interpreter_fails_replay
- test_report_alias_rejected_before_read
- test_pending_and_legacy_records_not_accepted_by_verifier
- test_calculation_failure_has_terminal_failure_no_report
- test_cash_control_bound_without_trades

## Remaining gates

Critical: independent owner/custodian controls, host holdout separation and unsigned
local digests remain unresolved (issue #13). The local path checks, source hashes and
SQLite protections are cooperative, not defenses against a privileged concurrent
writer, malicious import or modified process. A later artifact mutation is detected
on verification, not prevented by filesystem permissions. A synthetically consistent
receipt is not evidence of independent authorization. Direct legacy registration and
actual research entry points remain unbound. Failed/aborted outcome evidence uses
local error-class digests; explicit independent reconciliation of ambiguous pending
outcomes remains future work. No live or demo broker access or runtime configuration
changes. No research expansion, holdout inspection or performance claim.
