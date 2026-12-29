# Synthetic pre-fill denial recovery

This opt-in extension of the AT-R009 deny-only boundary does not introduce a
positive supervisor admission protocol. It covers only candidates reaching the
pre-fill hook after the existing news, loss and stressed sizing checks.

The caller supplies an existing private (0700) directory. A case ID maps to
one exclusive hashed child directory regardless of policy; a second writer or
recreated case cannot reuse that claim. Directory creation is synced to the
parent before a canonical begin record is exclusively created and synced.
The begin state is `blocked_before_supervisor_evidence`, not a pending order.
Only then is the live supervisor challenged. The worker still denies every
candidate. A final exclusive receipt with state `rejected_by_supervisor` binds the begin record, policy, case ID
and diagnostic probe. Files are synced before their directory. Errors at
either transition deny the entry and never call the loss reservation hook.

Both receipts explicitly state `order_state: no_order_created`,
`retry_authorized: false` and `trading_authorized: false`. Identical repeat
finalization in the active claim revalidates the existing receipt and re-syncs
it without rewriting or creating another event. Conflicting or partial final
receipts are preserved and rejected. After restart, explicit
`confirm_denial` accepts only the exact already-existing complete evidence,
re-syncs it, and does not probe again or create a missing final receipt.
The v2 draft schema rejects earlier v1 receipts; no migration or deletion is
performed.

Recovery is read-only: matching begin/final receipts report DENIED_RECORDED;
begin alone reports INTERRUPTED_BLOCKED; missing, partial, conflicting or
unexpected evidence reports MISSING_OR_AMBIGUOUS_BLOCKED. All statuses deny
retry and trading. Recovery does not delete, repair, reconcile or grant
authority. A readable record is not proof that a previous fsync succeeded.
No retry is allowed by recovery, including in a genuinely empty store.

Scope: cooperative Linux/local filesystem, trusted ancestor directories and
stable private owner. No independent anti-deletion or anti-rollback anchor,
no authenticated custody, no power-loss or storage-controller validation.
A same-UID actor can replace the whole store; provisioning a new directory
or changing case IDs is not a global replay-prevention mechanism. Complete
runtime startup must bind a stable store and independently frozen case IDs.
Pre-sizing rejections are not recorded by this extension; candidate input,
execution-intent and broker reconciliation are deliberately out of scope.
No historical research, paper-trading release or trading authorization.
