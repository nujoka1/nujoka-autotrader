# AT-R006 — Exact sizing and synthetic stressed-loss contract

Stacked draft on PR #50 (65f416ae3fbbae5664f4f7695b695d2296746078).
Scope: offline synthetic engineering only, no broker terms, no trading authority.

## Reproduced defect and correction

The prior Decimal division/multiplication could round up to a permissible grid
point *before* the final ROUND_FLOOR. With the existing risk policy, an equity
of 3999.99999999999999999999999999 USD, zero spread/extra, 0.01 stop distance,
1000 minimum/step, and 1 USD quote admitted 1000 units with reported loss 10 USD.
Exact rational comparison establishes 10 exceeds equity times the unchanged
0.0025 risk fraction. The new gate denies that case; 4000 equity is a positive
boundary control. Separate regressions cover margin and remaining loss buffers.

sizing.size_units and risk_gate.assess now use exact bounded rational
arithmetic, floor on the existing zero-anchored grid, and check all caps before
returning. No frozen risk limits or costs changed. Loss is exact terminating
Decimal; repeating estimated margin is reported as a conservative upper bound
at 18 fractional USD digits (or the proven exact budget if smaller), not used
as a rounded sizing input. The 128-digit/exponent input bound is a defensive
arithmetic resource limit, not broker metadata. cost_accounting.net_usd now
computes exact realized round-trip arithmetic from supplied fills and fees,
retaining signed financing and avoiding ambient Decimal context rounding.

## Explicit stress envelope

stressed_sizing.assess_stressed requires explicit EURUSD/USD scope, typed
Snapshot/Policy and CostEnvelope. The sum of baseline entry/exit slippage,
per-unit commission and financing debit points must exactly equal the
snapshot's existing extra_cost_per_unit. The actual quote spread and nominal
stop are already included by the gate, so additional spread widening, extra
slippage and stop gap are incremental per-unit losses. Fixed commission and
fixed financing USD debits are additional, distinct amounts (not duplicates
of per-unit amounts). No credits reduce sizing loss. There are no default
empirical costs; all scenario components must be supplied explicitly.

The same risk engine re-sizes using exact stressed loss = units times
(stop distance + observed spread + bound baseline costs + additive stress)
plus fixed USD debits. Both per-trade and remaining loss buffers include fixed
cost. For margin and leverage capacity, fixed costs are conservatively reserved
upfront; per-unit debit timing and dynamic margin are not modeled. The actual
quote still must pass its unchanged spread limit. A rejected scenario has
no claimed stressed loss. The result is hypothetical and never authorizes
research admission or trading.

## Verification

17 new tests, 28 existing targeted tests: all 45 passed locally. Independent
exhaustive grid oracle covers 30 combinations of five capital sizes, two
leverage limits and three gap increments, with fixture-only values. Includes
near-grid risk/margin/loss buffer regressions, context independence, exact
round-trip accounting, fixed fee rejection, unsupported currency, step
constraints, unchanged gates, and monotonicity under stress. Full CI pending
at publication.

## Compatibility and outstanding limits

No changes to previous tests, parameter values, cost defaults or market files.
The numerical fix can change exact boundary admissions, formatting or previous
receipt/replay outputs; any affected historical results need versioned reruns
and must not be silently overwritten. The historical replay still uses its
existing execution/cost assumptions and is not running the new stress
envelope through entire tick paths. Full R007 stress replays, variable spread,
latency, account-currency/lot conversions, broker-specific minimum commissions,
swap/financing schedule, margin changes, stop-out and actual fill calibration
remain outstanding. Synthetic loss estimates are not guaranteed maximum losses.
No new broker connection, service restart, real-money sizing recommendation,
or order submission.
