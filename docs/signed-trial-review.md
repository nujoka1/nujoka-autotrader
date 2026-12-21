# AT-R003 — synthetic signed review evidence

Base: draft PR #44 (0ce5ab9902a151790cf45ab562effa6ca445c9fa).
Scope: test-only independent-review contract, **not an execution gate**.

## Contract and controls

- `signed_trial_review.py::draft_claims`: only development-period content-bound
  synthetic receipts are admitted. Domain-separated claims bind the entire receipt
  hash, exact attempt/date interval, admitted absolute trial-store path and caller
  test scope, fixed synthetic acceptance-criteria hash, public-key policy hash,
  distinct proposer/reviewer key IDs, nonce, action, pending snapshot (if needed),
  and canonical UTC validity interval of at most 24 hours. No retrospective
  preregistration for an attempt already present in the registry.
- `verify_review`: requires both Ed25519 signatures over identical canonical
  claims. Ed25519 public keys have canonical SPKI DER encoding and SHA-256 IDs.
  Roles and principal IDs must differ; duplicated keys/principals, revoked,
  unknown or wrong-role keys, changed criteria/policy/binding, future or expired
  claims fail closed. Uses /usr/bin/openssl pkeyutl without shell, external
  services or private keys; timeout or missing executable prevents recording.
  Ubuntu OpenSSL with Ed25519 support is required. No custom cryptography or
  new Python dependency. Test keys are generated ephemerally and not committed.
- `trial_registry.py::inspect_attempt`: read-only, schema/metadata-admitted
  exact receipt/outcome snapshot; missing DB remains missing.
- `record_review`: records full canonical receipt, signatures, public policy,
  criteria and local recorded timestamp in a separate owner-only, versioned,
  append-only SQLite review ledger next to the synthetic trial store. Unique
  nonce and action/attempt constraints resist duplicate/concurrent recording in
  that ledger. Freshness and the trial metadata snapshot are rechecked under
  the review write lock. Review records explicitly deny execution and state
  mutation. No trial runs or terminal outcomes are created by this function.
- `list_reviews` admits all date/scope metadata before reading inventory.
  `audit_review` reads the stored record, verifies hash, receipt, metadata,
  historical signatures/policy and signed validity interval. Current policy
  match is reported separately. Historical verification is NOT current approval.

Pending review signs only a *recommendation to abandon without rerun*, tied to
the exact pending receipt metadata snapshot. Already-terminal or changed state
is rejected. No report content is read, no artifact removed/overwritten, no
terminal outcome appended. Applying a disposition is intentionally deferred
until a cooperative execution/recovery lock and enforced independent custody
can establish quiescence and atomically consume an approval. This revision does
not prove that an interrupted producer stopped or that its output is invalid.

## Validation

Python 3.12.16, OpenSSL 3.5.10, focused isolated source/test mirror:
`PYTHONDONTWRITEBYTECODE=1 python -B -m unittest discover -s tests -p 'test_*.py' -q`.
230 collected, 229 passed, one optional PyArrow skip, 24 new synthetic tests.
No existing protected tests edited. PR #44 offline and warehouse workflows
completed successfully (50837771955, 50837771868).

Exact new tests in tests/test_signed_trial_review.py::SignedTrialReviewTests:
- test_valid_dual_signatures_record_review_without_trial_creation
- test_forged_or_missing_signature_rejected_without_ledger
- test_tampered_claims_signed_or_unsigned_are_denied
- test_receipt_change_denied_even_for_matching_attempt
- test_wrong_role_same_key_and_duplicate_principal_denied
- test_revoked_key_denies_previously_valid_signature
- test_policy_change_invalidates_previously_signed_claims
- test_threshold_or_criteria_change_is_not_accepted
- test_future_expired_and_overlong_review_denied
- test_expiry_is_checked_at_consumption
- test_store_binding_rejects_copy_to_different_path
- test_nonce_and_attempt_replay_rejected_in_durable_store
- test_concurrent_consumption_only_one_record
- test_snapshot_and_expiry_rechecked_after_review_write_lock
- test_unbound_or_restricted_receipt_denied_before_snapshot
- test_no_retrospective_preregistration
- test_pending_recommendation_never_changes_trial_or_artifact
- test_pending_review_denied_if_outcome_appears_before_consumption
- test_append_only_review_guards
- test_ledger_alias_fails_without_opening_target
- test_record_tampering_detected_before_signature_check
- test_mixed_date_metadata_denied_before_record_decode
- test_historical_audit_after_revocation_is_not_reauthorization
- test_verifier_unavailable_fails_before_ledger_creation

## Boundaries and release blockers

Trust policy is supplied by the caller and restricted to test identities; the
module does not independently authenticate real persons, trusted public-key
policy, external clocks, revocation distribution or host permissions. Distinct
test keys do not prove two independent humans. Expiry (24h maximum) and scope
are synthetic engineering choices, not trading acceptance thresholds. Replay
prevention is local to the persistent admitted store, not global: deletion,
rollback or recreation at the same path needs independent custody and durable
external evidence. The review database and trial database are separate, so
snapshot recheck is not an atomic barrier against a concurrent trial writer.
No actual runner consumes the review; legacy and bound runners remain ungated.
A crash during initial ledger setup can require reviewed recovery; do not
silently initialize an existing empty/foreign database.

The additive inspect_attempt function changes the trial_registry.py fingerprint:
prior bound synthetic artifacts remain tied to their original exact source
revision, and replay against modified code must not be treated as equivalent.
No real market data, holdout reports, broker or running service was accessed.
Issue #13 independent owner/host controls remains critical. No real research or
deployment authorization.
