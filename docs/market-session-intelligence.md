# AT-I007 — Market session clock and attribution foundation

Draft, synthetic-only, stacked on AT-I006. No external market or calendar
requests, actual historical data access, broker access or service changes.
No trading filter, threshold fitting, or automatic promotion.

## Proposed clock conventions

Forex is decentralized. The following are explicitly a research convention
for time attribution, not actual exchange opening hours, instrument
availability or broker rules. Do not infer liquidity from a clock alone.

| Label | IANA timezone | Local weekday interval, end exclusive |
| --- | --- | --- |
| sydney | Australia/Sydney | 08:00–17:00 |
| tokyo | Asia/Tokyo | 09:00–18:00 |
| london | Europe/London | 08:00–17:00 |
| new_york | America/New_York | 08:00–17:00 |

Sydney and Tokyo represent Asia-Pacific clock windows, not every venue.
Each label is computed from the instant expressed in its own local timezone,
not from fixed UTC offsets. UTC input and the half-open development range are
required. Historical timezone rules are loaded from local IANA timezone data
(system or installed tzdata fallback); the exact timezone-rule bytes used by
the classifier are hashed with the policy parameters. This is system metadata,
not market or holdout data. Missing/invalid timezone rules fail rather than
invent an offset. The same UTC instant always receives the same label for a
fixed policy and the same rule hashes. A UTC instant resolves repeated local
wall times without a caller selecting a DST offset.

Additional New York clock proxies (not broker-specific):

- Weekend: Friday 17:00 through Sunday 17:00 New York time, end exclusive.
- Weekly boundary caution: ±15-minute window around Friday and Sunday 17:00.
- Daily rollover caution: ±15-minute window around Monday through Thursday
  17:00.
- Priority for a mutually exclusive attribution bucket: weekend, weekly
  transition, daily rollover, then the set of active clock sessions, or
  off-session proxy. All intervals are half-open. Raw session membership and
  local timestamps remain visible even when a proxy takes precedence.

The 15-minute buffers are proposed fixed assumptions, not proven costs, swap
rules, exchange closures or profitable entry times. Market holidays, broker
maintenance, precise weekly open/close, scheduled financing and actual
liquidity are unverified. No generic clock label authorizes trading.

## Causal attribution

`SessionClock.classify/classify_ms` only uses the supplied UTC timestamp,
immutable window rules and timezone bytes; never needs later bars or ticks.
`attribute_fixture` requires an explicitly bounded development month range
before iterating in-memory synthetic intents or closed trades. It groups
intent availability by clock bucket and realized closed trades by entry fill
bucket, distinguishes overlaps (e.g. London+New York), checks chronology,
trade arithmetic and non-overlap for a single candidate and reconciles totals.
Signal and trade counts are different cohorts, not a conversion rate. Each
trade contributes to exactly one entry bucket; no double counting session
overlap. Net points use the supplied simulator net result and are not dollars
or risk-adjusted returns. Exact numerator/denominator mean net points is
undefined for buckets with no closed trades. Empty controls are valid.

The API accepts in-memory data but cannot establish that a caller's values
are synthetic. Only synthetic fixtures are used by this draft. No file loader
or historical/simulation runner is changed here. Entry and exit policies
remain unchanged; no labels are used to rank or gate opportunities.

## Objective acceptance

`tests/test_market_sessions.py`: UK/US/Australia DST, US-Europe mismatched DST
weeks, Tokyo non-DST window example, exact open/close, repeated local time,
weekend, rollover and weekly transition boundaries, rule fingerprint/immutability
and missing timezone rules, invalid UTC and reserved interval rejection,
distinct intent and entry attribution, overlap reconciliation, empty
controls, invalid trade arithmetic and chronology.

Next: use comparable historical development-only samples after data/source
qualification to study actual time-of-day spreads, quote staleness, volatility,
liquidity, net outcomes and detection delays. Preregister policy and trial
receipt, include all session buckets and abstentions, apply consistent costs
and out-of-sample testing, and avoid retrospective session selection. Genuine
market/session suitability and profitability remain unestablished.
