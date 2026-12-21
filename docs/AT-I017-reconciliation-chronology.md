# AT-I017: reconcile only with post-execution evidence

Scope: receipt-bound offline synthetic fixtures. No broker operations, order
transmission, rearming, flattening authority, or research acceptance.

## Reproduced defects
- Reconciliation was considered fresh if observed within a two-second window,
  even if the observation was captured before the latest recorded execution.
- Evidence already persisted in the store could influence an assessment
  whose requested as-of time preceded the evidence's availability.
- Receipt-bound rejected wrong-intent events could prevent reconstruction:
  the writer recorded invalid transitions or conflicts, but availability
  recovery rejected their identity before replaying the recorded outcome.

## Correction
Both current net and gross flatness require the snapshot to have been
observed strictly after the latest applied execution availability timestamp.
Same-millisecond timestamps cannot prove order. Assessment also requires
the requested as-of clock to reach the last persisted operation availability
timestamp. This is deliberately conservative: availability is not a broker
execution timestamp. Later valid evidence can supersede an otherwise
consistent but chronologically insufficient snapshot.

Availability recovery now replays wrong-intent evidence through the existing
reducer/duplicate checks, and independently checks recorded outcomes and
projections; it does not apply an unrelated fill to this intent. Tampering
with a rejection still fails recovery.

Historical reconciliation outcomes remain audit-only; the corrected
freshness assessment does not reinterpret persisted events or change schema
10. Receiptless synthetic fixtures have no recorded execution clock and
retain their previous diagnostic behavior; they do not establish chronology.

## Verification
Five added regression methods reproduced three failures and one restart
error before correction. After correction the selected 116-test local
subset passed, including supervisor-facing abstention and halted restart.
Full repository CI is separate evidence.

No external position inventory has been authenticated. Multi-position
broker reconciliation, actual execution publication times, physical durability,
and complete integrated acceptance remain open.
