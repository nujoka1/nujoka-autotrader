# AT-R003 — atomic synthetic approval consumption and recovery

Base: PR #45, 29bbe9451d7f525b99f41abaf7455dea2dc7a613.
Scope: opted-in, test-only synthetic accounting/diagnostics. No research or
trading authorization.

## Contract

`autotrader/approved_trial.py::prepare_spec,draft_claims,signing_bytes` produce
a content-bound receipt and a new domain-separated atomic approval contract.
The consent is distinct from the older signed review/recommendation. Both test
signers must bind exact receipt, immutable input hash, frozen test criteria,
policy, dedicated store path/scope, gate source fingerprint, nonce, action,
expiry and (for recovery) exact pending metadata and absent publication.
The original bound implementation includes named source fingerprints and
interpreter identity, but the declared Git revision remains unauthenticated.

`approved_trial.py::evaluate,_admission,_consume` use the dedicated
`synthetic-approved.sqlite3` store (schema v2, new store only). Legacy
`trial_registry.py::register_trial,finish_trial` reject this basename, even when
the database is absent; callers cannot use the ordinary bound runner to reserve
or finish it. Existing v1 stores/runner interfaces are not migrated or upgraded.
Both signatures are checked against the current supplied test policy before and
inside the SQLite write transaction. The same transaction reserves the unique
attempt and persists the consumed authorization, including its nonce, full
receipt, public policy, criteria and signatures. The nonce is unique across
run and recovery actions. Directory sync follows commit, before calculation.
Failure during transaction rolls back both records; failure after commit leaves
a consumed pending reservation. No second calculation for that attempt.
A first-creation interruption may leave an empty/foreign database that requires
review rather than automatic initialization.

`_execution_lock` uses a persistent owner-only regular single-link Linux flock
inode, verifies the open inode, never unlinks it, and excludes competing opted-in
execution/recovery. The lock is held across approval consumption, calculation,
publication, exact byte hash/replay and terminal record. The report includes
the consumed approval identity, never authorizes trading, and is exported via a
fixed exclusive per-trial .part file, fsync, exclusive link, unlink and directory
sync. Failed publication preserves staging/final artifact evidence. Completion
checks the historical signatures, pinned gate/implementation and exact report
bytes/replay before appending the single terminal outcome.

`abort_pending` requires a fresh dual-signed **abort_without_publication**
approval, not a previous recommendation or original run approval. It acquires
the same lock, requires isolation of the exact pending attempt, verifies
historical authorization evidence and current recovery approval, refuses any
final report or .part artifact (including invalid aliases), and atomically
consumes the new nonce and appends an aborted terminal record. Never reruns or
auto-completes, and never deletes an ambiguous artifact. Post-publication
pending trials need a later separately reviewed reconciliation protocol.
`inspect,verify_completed,verify_aborted` provide read-only admitted snapshots
and historical signature/receipt/artifact verification (not current permission).

## Validation

Python 3.12.16, OpenSSL 3.5.10, focused isolated source/test mirror:
`PYTHONDONTWRITEBYTECODE=1 python -B -m unittest discover -s tests -p 'test_*.py' -q`.
257 collected, 256 passed, 1 optional PyArrow skip; 27 new tests.
Existing protected tests unchanged. PR #45 O/W succeeded (50839223784,
50839223886). Tests use generated ephemeral test keys, invented RoundTrip
fixtures and temporary databases. One genuine Linux child-process termination
via os._exit after the consume/reserve commit demonstrates lock release,
persistent pending state, replay denial and explicit fresh signed recovery.
This is not a physical power-loss or hostile-writer test.

Exact test functions in tests/test_approved_trial.py::ApprovedTrialTests:
- test_approval_and_reservation_committed_before_calculation
- test_forged_or_missing_approval_never_reserves_or_computes
- test_old_recommendation_signature_cannot_authorize_execution
- test_revoked_signer_or_changed_gate_denied
- test_changed_synthetic_inputs_denied_before_admission
- test_legacy_runner_and_direct_registry_cannot_use_dedicated_store
- test_store_scope_signature_cannot_be_moved
- test_replay_same_approval_never_calculates_twice
- test_nonce_reuse_different_attempt_rolls_back_reservation
- test_atomic_reservation_rollback_on_consume_failure
- test_real_child_process_death_after_consumption_releases_lock_no_rerun
- test_active_execution_lock_blocks_recovery_and_execution
- test_abort_consumes_new_signature_and_preserves_no_report
- test_aborted_verification_rejects_later_artifact_or_tampered_recovery
- test_recovery_nonce_collision_rolls_back_abandonment
- test_report_appearing_after_recovery_signing_blocks_abort
- test_post_publication_crash_leaves_report_and_pending_no_abort
- test_partial_staging_publication_is_preserved_and_blocks_abort
- test_initial_directory_sync_failure_never_computes
- test_recovery_failure_after_consumption_rolls_back_both_records
- test_signed_abort_cannot_be_passed_to_execution
- test_report_byte_mutation_fails_completed_verification
- test_consumed_evidence_tamper_fails_completed_verification
- test_existing_empty_foreign_store_not_initialized
- test_lock_alias_rejected_before_store_creation
- test_append_only_replacement_and_delete_denied
- test_restricted_metadata_denies_before_receipt_payload

## Remaining gates and known tradeoffs

The dedicated path, source and scope checks are cooperative local controls.
There is no independent trusted policy distribution, identity, external clock,
revocation authority, or cryptographically anchored backup/rollback detection.
A privileged writer or old software outside the new protocol is not constrained
by Python locks; old runners remain usable at their separate store paths.
Global replay after store deletion/rollback at the same path is not prevented.
Key revocation during an already-consumed run is not an asynchronous stop
mechanism. The signature expiry limits admission, not the duration of an
already-authorized synthetic calculation. SQLite FULL and explicit fsync are
used but durability depends on the filesystem, OS and storage; only process
termination and injected errors are tested. Reviewed repair of an ambiguous
published report and first-creation interruption remain open. No change to real
runner admission, broker connectivity, acquisition, holdout or services.

The reservation/terminal API change alters the trial_registry.py source
fingerprint. Earlier bound synthetic artifacts must be replayed against their
original pinned revision; do not silently migrate or retroactively authorize
any report. Keep all work draft; issue #13 independent custody/protection still
blocks actual expanded research and deployment.
