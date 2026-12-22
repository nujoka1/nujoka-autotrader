# AT-M007 — persistent loss restriction (synthetic only)

## Contract

The proposed candidate adds an isolated, persistent two-consecutive-net-loss
latch. The threshold is a pre-research hypothesis, not a calibrated risk
parameter or recommendation. The otherwise identical count-only control logs
outcomes but does not latch. Both variants still enforce the existing sizing,
drawdown, daily loss, market and news gates. No existing risk defaults change.

- Net P&L is computed from executable-side synthetic fills, slippage already
  reflected in prices, explicit commission and financing; exact arithmetic
  verifies the journaled amount against the reserved position. A negative
  result increments the streak, a positive result clears an unlatched streak,
  and an exactly flat result leaves it unchanged.
- The journal is restricted to an explicitly dedicated fixture directory and
  development timestamps. One cooperative owner holds a file lock. The
  append-only sequence uses canonical JSON, predecessor hashes, exclusive
  file creation and file/directory fsync. One unresolved reservation at a time;
  reservation must succeed before a hypothetical fill. Case IDs cannot be
  reused, including after reset. Identical close retransmission is idempotent.
- Protective stop/time/gap/target exits are not conditional on a journal read,
  news state or latch. When the close cannot be persisted, the case still
  reports the actual simulated close and a journal fault; unresolved exposure
  remains a blocker. The case does not assert flat based on silence.
- Restart needs an exact, independently retained head checkpoint and always
  appends a restart hold. No truncation, deletion, automatic reset or stale
  checkpoint acceptance. An unmatched reservation must be reconciled using
  its matching completed synthetic trade; an asserted flat state alone is
  insufficient. An ambiguous write may need externally reviewed recovery,
  rather than assuming the most recent record is durable.
- A fixture HMAC permit binds journal, exact current checkpoint, unique
  authorization ID, reviewer, timestamps and a fresh complete flat receipt
  (gross long/short and pending orders all zero). The verifier has an explicit
  fixture key. Resume and reset-loss are separate actions and cannot clear
  each other's blockers. A prior authorization cannot be reused.
- Reports identify the exact variant policy, case, last observed journal
  checkpoint and any fault. The cached snapshot is diagnostic only; every
  new reservation verifies the complete chain. Reports never authorize trades
  or accept research.

## Evidence and limitations

`tests/test_pullback_loss.py`: exact two-loss latch, count-only control,
win/flat semantics, duplicate/conflicting receipts, exact net accounting,
restart and separate reset authorization, stale/nonflat/forged permits,
owner lock, partial/corrupt records, wrong scope/checkpoint, real synthetic
formation/entry/stop path, unchanged risk and news rejection, failed directory
sync, and protective exit/reconciliation after journal closure.

The journal is a bounded single-owner/single-stream synthetic fixture, not a
production ledger; full replay before mutation is intentionally conservative
and has quadratic cumulative I/O. It does not implement secure independent
checkpoint custody, real broker reconciliation, production signatures,
multi-process hostile-writer protection or portfolio/currency aggregation.
The HMAC proof authenticates the supplied fixture assertion, not an actual
broker account. No demo or live orders, historical payloads, holdout access,
acquisition/service changes or strategy promotion. Production integration
requires separately reviewed recovery, key custody, durable broker evidence,
and acceptance gates. M008 preregisters comparative fixture research before
any independently qualified development data can be used.
