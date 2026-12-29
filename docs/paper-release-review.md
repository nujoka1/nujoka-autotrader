# AT-R009/R012 — Synthetic paper release review contract

This increment freezes the conditions for review of one generated synthetic
paper case. It does not clear a supervisor halt, open a simulated position,
authorize paper/demo/live operation, or add a broker adapter. It is deliberately
stacked over the consolidated validation candidate, not merged into it.

The current deny-only supervisor and persistent pullback runtime remain
unchanged. A separate future fixture runner must implement durable one-shot
consumption before attempting any simulated fill; no existing path is wired
to this review result.

## Conditions

- Explicit synthetic-paper-only plan: fixture case ID; runtime, candidate,
  tape, implementation, default risk policy, loss snapshot and fixture trust
  SHA-256 identities. Match external plan and trust pins and exact case scope.
- Two actual Ed25519 signatures, distinct test proposer and reviewer
  principal/key material, dedicated signing domain, no revoked signers.
  Use bounded canonical JSON bytes; no private keys in the evaluator.
- Fixture plan window at most 60 seconds; observation at or after issue,
  no more than 2 seconds old on both clocks; same boot; no rollback, future
  timestamp or excessive clock disagreement. These are fixture bounds.
- An affirmative persistent halt and explicit absence of any prior attempt.
  Missing, malformed or ambiguous state blocks; health alone is insufficient.
- Typed supervisor reply is reachable/healthy and reports persistent halt.
- Typed gross-flat recovery says reconciliation is unnecessary; unknown,
  contradictory or net-only evidence must remain blocked.
- Exact loss-journal snapshot bound to the plan, no reservation, no restart
  hold, no consecutive-loss latch; require two-loss-latch mode and streak
  below the existing limit. No reset of the journal is performed.
- Clear news result with two distinct artifact IDs and no event IDs.
- Re-run the existing default risk gate on a *counterfactual copy* of the
  halted snapshot, evaluated at the review clock. Use unchanged default
  policy. Failed freshness, account/flatness, spread, daily loss, drawdown,
  margin or sizing checks deny. The actual input stays halted.

A passing result is fixture_review_eligible_halted. All results have
paper_authorized, trading_authorized and retry_authorized false.
This is NOT a release receipt. The caller can repeat a pure review;
no replay protection is claimed from a plan hash or prior_attempt flag.
Existing strategy selection/market suitability, confirmation, calendar,
loss accounting, fill and protective-exit checks must remain independent.

## Trust boundary and next implementation

The observations, clock, halt/attempt state and artifact hashes are
caller-supplied test values; the signature proves agreement of test keys
over the plan, not the origin, freshness, or truth of those observations.
The policy does not measure the runtime, journal files or environment or
launch an independent child. Signatures are for the plan only. Real identity
custody, durable exclusive claim, binding to measured runtime and revalidated
journal, fresh independently sampled challenge and full gross reconciliation,
invalidation on interruption and verified terminal accounting must be wired
before any positive simulated entry. No rearm of an existing halted store,
live/demo broker or trading authorization is included.

Tests use ephemeral keys, genuine signature verification and typed synthetic
observations, test both passing diagnostics and fail-closed cases, and retain
the halt. Existing protected tests and risk limits are unchanged.
