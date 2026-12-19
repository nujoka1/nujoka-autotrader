# AT-I012: synthetic execution lifecycle and exposure protection

Base: AT-I011 revision 37c8a932382537149f1d0765faa4839449fb9a7e.
This increment is offline only. No broker transport, credentials, dispatch,
live order creation, or modification of the running acquisition checkout.

## Acceptance contract

1. Inspect existing lifecycle, journal and reconciliation interfaces before
   introducing competing state machines.
2. Bind immutable synthetic intent identity to admission receipt, instrument,
   direction, quantity and protection contract. A receipt hash alone is not
   authorization. Direction must be explicit synthetic input.
3. Model pending, unknown, rejected, partial, filled, open-unprotected,
   protected, closing and reconciled-flat states. Reject impossible transitions.
4. Deduplicate events by identity and payload; conflicting duplicates halt.
   Unknown outcomes require reconciliation, never automatic resubmission.
5. Treat exposure as unprotected until independent synthetic confirmation
   covers the full open quantity. Closing requests are not proof of flatness.
6. Persist state and events atomically; restart halted until reconciliation.
   Test interrupted transactions, duplicate events and corrupted state.
7. Produce deterministic audit records and fault-injection regression tests.
8. Verify CI discovery, document limitations and retain draft PR.

## Non-goals

Real broker semantics, real-time watchdog guarantees, authenticated account
state, stop execution guarantees, live risk reservations and release approval
are not established by synthetic tests. No automatic fallback to a lower-ranked
candidate or retry of an unknown order. No changes to protected holdout data.
