# AT-I013 — Independent runtime supervision

Base: AT-I012 head 14f465bfa06ba8bf5bb72cdd74ede03ff3547092.
Scope: synthetic/offline only. No broker calls, order dispatch, credentials, or live authorization.

## Acceptance contract

1. Independent process observes worker heartbeat and feed progress. Worker cannot self-certify supervisor health.
2. Use monotonic elapsed time for local deadlines and UTC timestamps for quote age. Reject future timestamps, clock rollback and malformed input.
3. Synthetic policy: missing supervisor heartbeat after 5 seconds blocks admission; quote age above 3 seconds or absolute clock skew above 1 second blocks admission. Feed inactivity at 30 seconds blocks and at 120 seconds requires reconciliation before any hypothetical flatten request. No flatten dispatch.
4. Persist halt across process restart. Missing/corrupt state fails closed. No automatic rearm.
5. Distinguish unknown exposure from confirmed flat; historical flat evidence is not current broker evidence.
6. Test deadline boundaries, duplicate/out-of-order observations, worker death, supervisor death, storage errors and restart. Test no trading authorization on every path.
7. Inspect existing watchdog, freshness, lock and ledger modules before introducing parallel abstractions.
8. Draft PR and verify offline and warehouse CI logs.

## Limits

Thresholds are provisional synthetic acceptance parameters, not broker-calibrated safety guarantees. A local supervisor cannot guarantee execution during network outages or power loss. Independent process ownership, durable state and failure injection must be demonstrated before claiming runtime resilience. Existing historical acquisition and restricted data remain untouched.
