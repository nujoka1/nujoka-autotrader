# Existing execution architecture audit

Reviewed execution_ledger.py, broker_reconcile.py, shadow_runtime.py and journal.py
at AT-I012 branch starting from 37c8a932382537149f1d0765faa4839449fb9a7e.

Ledger already provides BEGIN IMMEDIATE, WAL, FULL synchronous, foreign keys,
one active reservation and startup halt. Preserve legacy shadow compatibility.
Journal is diagnostic only; do not use a separate database for authoritative
exposure changes. Broker reconciliation is flat-only; do not interpret it as
confirmation of an open position.

Gaps: no partial quantities or protection confirmation; unknown can transition
to cancelled without evidence; lifecycle events lack external identity;
shadow entry/exit details and transitions use separate transactions;
reservation not bound to AT-I011 receipt; no complete restart reconstruction.

Design: extend the existing ledger architecture with versioned synthetic
intent/event contracts and atomic exposure updates. Do not silently migrate
legacy active reservations or allow old and new writers to bypass one another.
Require explicit schema compatibility checks before enabling the new path.
Keep all dispatch authorization false. Existing shadow runtime is not upgraded
to the new lifecycle by this audit.

Acceptance requires tests for conflicting duplicate events, unknown outcomes,
partial fills, protection coverage, restart and transactional failure. Source
inspection only; no new runtime tests executed in this increment.
