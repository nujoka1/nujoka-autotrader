# AT-M003 — market suitability for the synthetic momentum–pullback hypothesis

**Scope:** synthetic diagnostics only. No data loader, trial approval,
news availability assertion, position sizing, orders, live/paper runtime,
broker calendar, or measured market depth. This module does not select a
variant, optimize any threshold, or assert that a market is tradable.

## Composition and frozen candidate variants

`PullbackMarketGate` owns one ordered stream of closed M1 and timed
bid/ask observations and the existing `MomentumPullback`, `MarketConditions`
and `SessionClock` state. It derives complete UTC M15s from exactly 15
contiguous and aligned M1s. Observations are stamped at actual processing
availability, not bucket open. M15 ATR uses the existing exact doubled-point
calculation with 60 reference and 20 recent true ranges (one earlier close
is required). The recent and older reference windows do not overlap. This
does imply roughly 20 hours of contiguous M15 coverage before a decision.
Missing minutes reset all context, including quotes, partial M15, activity,
and the existing setup tracker. No forward-fill or carry across gaps.

The same existing quote/volatility policy and timezone-rule fingerprints
are bound to the new configuration hash, along with the setup hypothesis
and all fixed variant definitions. There are three proposed, one-factor
research comparisons, not three proven strategies:

| Variant | Session clock proxy | Volatility band |
|---|---|---|
| london_or_ny_normal_high | London OR New York | Normal or high |
| london_ny_overlap_normal_high | London AND New York | Normal or high |
| london_or_ny_high_only | London OR New York | High only |

These named hypotheses use existing local-time session windows and IANA DST
rules. Weekend, weekly-transition and daily-rollover proxies always block,
even if a raw session membership overlaps. Exact clock conventions are not
broker-market opening times or independently qualified holiday calendars.

## Shared abstention

- Existing market-condition missing/stale bar, quote-side/receipt age,
  spread-reference warm-up or zero reference, absolute spread and relative
  spread expansion, large midpoint jump, receipt gap and extreme volatility
  flags block all variants. No existing policy constants changed.
- An M1 is stale at or after one more minute has elapsed from its close.
  The current completed M1's tick count must be >= half the median count of
  the prior 21 contiguous M1s (exact integer ratio, evaluated without current
  count in reference). The 21-bar/half-median choices are new, frozen
  **uncalibrated research assumptions**, not measured liquidity thresholds.
  Tick count measures recorded quote activity only; it is not volume,
  depth, actual order capacity, or liquidity evidence.
- A false market flag blocks setup eligibility; there must be a current
  armed setup, not expired at the observation time, whose observed formation
  time was within that variant's session. Market suitability is distinct
  from setup eligibility. No confirmation or fill occurs, and no eligibility
  implies authorization. Conditions are current observations: the module does
  not assert the full market gate passed at formation just because it passes
  now. The next ticket must own confirmation lifecycle, form/trigger-time
  gate checks and intrabar invalidation. No automatic resurrection policy is
  implied. News is explicitly unchecked (M006).

## Validation

New fixtures exercise normal/high/low/extreme variants, activity boundaries
and prior-only references, wide/expanded spread, stale quote side/receipt
and M1, quote gap/jump, DST including US/UK mismatch, weekend/rollover,
incomplete M15, late availability, missing-minute reset, missing/zero
references, reject-before-mutation, active setup plus expiry, policy identity
bound to timezone rules and prefix invariance. Existing market-session,
market-condition and momentum tests are unchanged.

## Next

AT-M004: later-observation continuation confirmation, gate checks at formation
and confirmation, conservative invalidation priority, expiry, no same-bar
hindsight, fixed tick-count/range proxy ablation. AT-M005 adds executable
quote-side price/stop/target handling and cost-aware sizing; AT-M006 handles
verified news schedules. Actual comparative research remains blocked by
development qualification, trial custody and protocol acceptance. No restricted
historical payload access.
