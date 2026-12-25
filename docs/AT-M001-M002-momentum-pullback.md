# AT-M001/M002 — causal momentum–pullback setup hypothesis

Status: **synthetic specification only**. This is not an approved strategy,
registered execution trial, profitability result, or broker adapter. The module
does not accept files or generate orders. The existing catalogue, cost model,
risk policy and runtime are unchanged.

## Proposed fixed hypothesis

The companion pullback prototype motivated a single EUR/USD candidate. Its
floating-point historical loader, optimistic same-bar entry-first ordering,
fixed-UTC session and cost/risk placeholders are explicitly not adopted.
The new protocol is `eurusd_momentum_pullback_setup_v1`, with configuration
fingerprint `fb0bb5de7938d4d4db82934ba14703ee09ad515112a64be85bffe4176182ba49`.
This is a configuration fingerprint, not a code or trial artifact hash.

| Element | Definition |
|---|---|
| Price | Integer doubled quote points: mid = bid + ask; EUR/USD scale 200000, 20 doubled points per pip. |
| M1 | UTC aligned half-open minute, supplied ticks in nondecreasing timestamp order; equal timestamps preserve order. No empty candles. |
| M5 | Exactly five contiguous M1s in a UTC-aligned bucket. OHLC from the constituent mid bars, counts summed. Published at observed completion, never at the bucket open. |
| Warm-up | 14 true ranges plus preceding close, followed by 15 impulse bars and at least one retracement bar. ATR is the exact arithmetic mean before the impulse; this differs from the prototype's Wilder-style smoothing/peak-time ATR. |
| Impulse | 15 completed bars including the unique directional extreme at the last bar; first directional trough at least two bars before peak; amplitude >= 3 prior ATR. |
| Pullback | 1–5 completed bars; no revisit of peak; depth > 0 and <= half of impulse; mean range strictly smaller than last 3 impulse ranges. Latest eligible peak preferred; ambiguous simultaneous directions abstain. |
| Levels | Directional pullback extreme + 0.2 pip trigger buffer and opposing extreme - 0.3 pip invalidation buffer, reflected for shorts. Distance 3–15 pips inclusive. These are midpoint diagnostics, **not executable prices/stops or position sizing**. |
| Lifetime | One armed setup at a time, frozen until invalidation or expiry; expire at formation close + 3 minutes (exclusive at expiry). A delayed observation at or after expiry cannot arm. No same-bar rearm on terminal transition, no reuse of consumed peak within contiguous history. |
| Discontinuity | Any missing M1 resets M5, ATR and setup; no carry across gaps or forward-fill. UTC buckets are independent of DST; local session DST policy is not implemented here. |

Long and short definitions use sign reflection over exact integers. Every bar
must be completed and available by the explicit monotonic observation time;
out-of-order bars or availability are rejected before state mutation. The
stream has bounded memory. Actual completeness/receipt times are assertions
from the supplied fixtures, not independently authenticated; this is not an
OS holdout seal. Synthetic timestamps are restricted to the development
period before obtaining the supplied iterator. No real research data is read.

## Acceptance evidence

`tests/test_momentum_pullback.py`: exact odd midpoint, M1/M5 parity with
`candle_store.derive_fast`, half-open interval and no empty bars, malformed
prices, future/duplicate/backwards input, complete-only M5, delayed publication,
UTC/DST continuity, weekend-like reset, fixture long/short symmetry, fingerprint,
negative setup fixtures, invalidation vs expiry and consumed-peak behavior,
late arm rejection and prefix invariance. This is synthetic logic validation;
neither source authentication nor exhaustive state proof.

## Remaining dependencies

M003 session/regime/quote quality, including explicit daylight-saving calendar
and prior-only activity/spread gates; M004 causal continuation confirmation
on later observations (no same-bar hindsight); M005 executable quote-side
stop/target/cost/sizing and adverse-gap handling; M006 news availability;
M007 persisted loss rule; M008 pre-registration, comparative annual/regime
research under qualified development data and independent trial custody.
No wall-clock supervisor or restart behavior is implied here. No holdout
evaluation, parameter sweep, historical replay, or trading authorization.
