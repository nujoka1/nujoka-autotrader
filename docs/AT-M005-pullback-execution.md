# AT-M005 — isolated synthetic quote-side execution and exit management

**Scope:** one explicitly fixed candidate and at most one isolated hypothetical
round trip per case, EUR/USD with a synthetic USD account. No historical
loader, real account, order authority, broker connection, deployment, portfolio
equity evolution, or profitability evidence. M006 news is explicitly unchecked.
The existing risk policy, cost accounting, stressed sizing and M001–004
thresholds are unchanged. M004 exposes immutable last-M1 evidence and a
diagnostic market snapshot for same-observation fill checks; its prior
confirmation behavior is unchanged.

## Candidate definitions and timing

Twelve proposed combinations are the fixed cross product of three market
variants, two confirmation variants and these two exit definitions:

* `fixed_2r_30m`: absolute structural stop, gross 2R target, 30-minute
  maximum holding-time exit request.
* `fixed_2r_30m_m5_loss`: same, with additional adverse/non-improving M5
  close-to-close momentum exit. Both complete contiguous M5s must have
  opened at or after the simulated entry; no pre-entry partial bar.

Candidate selection is explicit when constructing a case, not adaptive.
These are specification identities, not admitted/preregistered market trials;
the complete fixed family must be registered before comparative research (M008).
Timing and all cost/stress components are explicit scenario inputs, with no
empirical default here. Configuration hash binds candidate, costs, timing and
unchanged risk policy; the M004 policy hash is separately recorded when
confirmation occurs. Neither is a source hash or a complete trial receipt.

## Entry and exact sizing

The case owns M004; it cannot accept external confirmation assertions. After the
first selected confirmed variant, it waits for the first eligible later quote
(strictly after confirmation and at or after configured entry latency), before
the exclusive minimum of entry expiry and original setup expiry. Both quote
side timestamps must be strictly after confirmation. Quote continuity,
unbreached structural stop, current M003 market/setup gate and midpoint
trigger are rechecked; an adverse quote, expiry, discontinuity, failed check
or missing/invalid account fixture is terminal for this entry. A caller must
supply an explicit already-available account fixture; the independent unchanged
risk gate validates freshness, demo/reconciliation/flat/halt flags and
equity/margin/loss constraints.

For longs, pay ask plus adverse entry slippage; for shorts, sell bid minus
slippage. Convert the doubled midpoint invalidation into an absolute quote-grid
stop by rounding away from entry (floor long, ceil short). Reject if current
liquidation side is already at/beyond the stop or if fill-to-stop distance
exceeds the existing setup maximum. The target is two times the actual
entry-fill-to-stop distance, before costs, from entry. No guaranteed reward
or cap on realized loss is implied.

Use `assess_stressed` with actual bid/ask and **liquidation-side mark to
stop** distance. The independent gate adds spread once plus baseline
entry/exit slippage, commission/financing, incremental spread/slippage/gap
stress and flat fees. Size is exact, floored to fixture unit grid; no policy
relaxation. Stress increments are sizing assumptions, not extra realized
charges. No real contract/minimum, mark-to-market capital path, swap schedule,
account conversion or broker margin calibration is established.

## Exit and failure semantics

- Observe protective stop and target on executable liquidation side (bid long,
  ask short); a target touch on the opposite side is insufficient. M5 adverse
  close and maximum time can request liquidation. Missing M1, quote
  discontinuity or observed stale quote can also request it.
- Stop is evaluated first at each received quote and overrides a pending
  target/time/momentum/gap request without postponing the existing request
  timestamp. No inferred stop/target touch or fill from midpoint OHLC alone.
- The exit executes only on a later observed quote at/after exit latency,
  with a liquidation-side event strictly after the request and a fresh side.
  No spread/session/news gate delays a protective exit. An adverse gap is
  priced at the actual later quote less adverse exit slippage, not the
  idealized stop/target. No synthetic price is fabricated during silence,
  missing ticks or end of input; open/pending exposure is explicitly retained.
  Hold time bounds the exit request, **not** guaranteed liquidation time.
- Realized round-trip USD uses exact quote-side fills and explicit per-unit
  and fixed commission/financing debits, with no double-count of spread,
  slippage or sizing-only stress. Loss can exceed the stressed estimate;
  report that explicitly rather than capping it. No partial fills, provider
  execution depth, quote-stream completeness, broker-side stop confirmation,
  funding/rollover schedule or live supervisor is modeled.

## Evidence

New execution cases exercise both reflected sides, absolute stop rounding,
exact sizing and accounting, latency, exclusive expiry, stale/small/missing/
unreconciled account fixtures, market/trigger recheck, pending quote gap,
adverse gap, wide-spread protective exit, stop override, target-side touch,
silence, stale exit side, M1/quote gaps, complete-only M5 momentum, identity
and reserved-time rejection. Existing M001–004 and exact risk/cost tests are
unchanged. These are synthetic logic checks only.

## Next

AT-M006: verified as-of event schedule at formation/confirmation/pending
entry, inclusive +/-30-minute news restrictions, reject missing or
contradictory evidence, protective exits unaffected. AT-M007 persisted loss
hypothesis; AT-M008 complete preregistered comparative research requires
qualified development data and independent trial custody.
