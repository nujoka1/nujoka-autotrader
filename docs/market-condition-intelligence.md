# AT-I008 — Offline market-condition intelligence

Status: synthetic fixture diagnostic only. Not a strategy, calibrated market model, risk permission, live integration or evidence of profitability.

## Input contract and units

`autotrader/market_conditions.py` accepts typed EUR/USD mid bars and quote events with explicit UTC epoch milliseconds. It rejects timestamps outside the existing development window before changing tracker state. It does not open files or acquire data. One nondecreasing availability clock spans bars, quote updates and observations; backdated observations fail. A completed aligned 15-minute bar must be available at or after its close, contain at least one tick and have valid OHLC. Quote event times cannot exceed availability; sides must be positive, uncrossed and nondecreasing in time. Receipt times must increase strictly, at least one side timestamp must advance, and an unchanged side timestamp cannot claim a changed price. Repeated heartbeats do not pad the reference. A future adapter must reconcile sequencing for actual feeds with equal-millisecond events rather than silently discard or fabricate timestamps.

Prices use integer EUR/USD points (scale 100,000) for bid and ask, and doubled-point mid OHLC (scale 200,000). ATR is an exact rational in ordinary points; normalized ATR in basis points divides doubled-point ATR by doubled-point close and multiplies by 10,000. Ratios preserve integer numerators and denominators, so comparisons do not depend on floating-point rounding. Bar freshness is measured from close; delayed availability is separately reported.

## Frozen initial research hypotheses

* Simple true ranges include the previous contiguous close. Compare the latest 20 ranges with the preceding 60 non-overlapping ranges. Require 81 contiguous completed bars; reset on missing intervals, including weekend gaps. No synthetic gap-crossing return is included.
* Recent/reference ATR ratio: low at or below 0.75; high at or above 1.5; extreme at or above 3; normal otherwise. A zero reference or stale bar (>15 minutes from close) makes the band unknown. High volatility alone is not a stress finding.
* Compare the current spread with the median of 21 prior fresh observations (excluding the current event). Flag spread expansion at 2x or more; wide spread above 30 ordinary points (3 EUR/USD pips). Zero reference is unverified, not an infinite ratio.
* Quote age uses the oldest side, not simply receipt time; receipt and side age limits are 2 seconds inclusive. Expiry of the previous quote by the next receipt, stale sides, or a receipt discontinuity >5 seconds clears the prior spread baseline and suppresses the midpoint jump across that break. A receipt gap >5 seconds is reported separately even after a fresh quote arrives. No independent timer is introduced here.
* The contiguous midpoint change (bid + ask, doubled points) is compared with the reference ATR available at observation time, flagging a jump at 1 reference ATR or more. This is a stress proxy, not a realized execution cost. Stale quote prices may be displayed as historical observations but do not generate current spread/jump flags.
* Missing, stale, incomplete or degenerate evidence produces `unverified`, taking precedence over stress flags. Complete evidence can yield `stress_proxy` or `observations_ready`; neither grants permission. Every observation has a frozen policy hash; `trading_authorized` is always false.

These thresholds are descriptive proposals, not selected using real data or fitted to demo fills. Existing policy/risk/runtime code does not call this diagnostic. The hash identifies this diagnostic's constants and unit convention, not the executable or data provenance.

## Limits and acceptance

Bid/ask spread, receipt freshness, and observed midpoint changes are quote-quality indicators, not available depth, actual fill probability, market impact, or executable liquidity. The median is event-sampled rather than time-weighted, so sampling cadence can matter. An observation cannot recover events that were never delivered to it. QDM historical timestamp semantics and independent receipt/side-time availability must be qualified before any replay adapter can claim these measurements. Gap reset may leave a substantial opening-session warmup. The window intentionally excludes outage/weekend moves; a separate gap-risk model would be needed for positions carried through closures.

`tests/test_market_conditions.py` exercises non-overlap and warmup, missing bars, true range and odd doubled-point arithmetic, threshold boundaries, stale side/receipt/closed bar, delayed availability, zero references, invalid/future inputs, heartbeat rejection, continuity resets, spread exclusion, immutable prefix results, and reserved-time rejection using generated fixtures. The component cannot authorize orders. No historical partitions, broker, account, running service or Quant Lab are involved.
