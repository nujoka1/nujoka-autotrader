# AT-M004 — causal continuation confirmation

**Scope:** synthetic, non-executable confirmation evidence only. No historical
loader, trading authority, broker, fills, risk sizing, news approval or
profitability assertion. The previous M001–003 rules and existing tests remain
unchanged.

## Ordered lifecycle

`PullbackConfirmation` owns a single M003 gate and its M001–002 setup stream.
No external gate/signal snapshot is accepted. Calls are ordered by explicit
development-period availability, never historical future suffix. A newly
formed setup is assessed once, immediately after its completed M1 is processed.
Each of the three market variants is assessed separately; only the variants
whose full M003 gate passes can arm. The fresh as-of midpoint must also be
strictly between the setup's invalidation and trigger; already breached
or already broken setups are rejected. Formation evidence is immutable and
included in emitted transitions. A rejected variant cannot later resurrect.

A tick/quote **never confirms** a setup. The first subsequent completed M1
close at or beyond the directional trigger is the only confirmation
opportunity; this is a stricter research hypothesis than a stop-entry touch.
The entire confirmation minute must open at or after the availability of the
formation, not just the historical formation close. Delayed formation can
therefore shorten the available confirmation window. If a later breaking
minute overlaps the pre-formation interval, reject it rather than look for
a better later break.

At confirmation, all the originally armed variants recheck the M003 gate
at the actual decision as-of time. Both bid and ask observation timestamps
must be at or after the breaking bar's close, the quote must already be
available, and the observed midpoint must still reach the trigger. This
conservative synchronization rule may materially reduce opportunities and
requires future evaluation with qualified data. It cannot be relaxed by a
later same-timestamp quote after a terminal decision. Feed an available
boundary quote before its M1 close event if it is to count; inputs of equal
availability have the explicitly supplied order. No guarantee about source
completeness or physically simultaneous event ordering is made.

## Fixed candidate comparisons

Pair each existing market-variant definition with exactly these two
confirmation modes (six combinations, all reported, none selected):

| Mode | Requirement in addition to market and timing checks |
|---|---|
| close_break | Later fully observed M1 directional close reaches the trigger; current fresh observed midpoint still reaches it. |
| close_break_activity_range | Same, plus tick count **strictly greater** and doubled midpoint high-low range **strictly greater** than those of the fixed formation bar. |

The activity/range ablation is an uncalibrated fixed hypothesis. Tick count
is quote activity, not actual volume or depth. Formation bar reference
cannot be changed or updated by the confirmation bar. The configuration
identity binds M003's identity and the declared confirmation protocol;
it is not a source-code hash or a trial-admission receipt.

## Conservative cancellation

- Any later completed M1 adverse extreme touching the invalidation cancels
  before considering its close. If a bar touches both levels, assume no
  accepted confirmation; never assume beneficial intrabar ordering.
- An observed adverse midpoint quote cancels before any subsequent
  confirmation. Missing M1, quote discontinuity, stale side/receipt on
  completed M1 or explicit clock advance, or exclusive M001 expiry cancels. A stale quote
  interval cannot be repaired later for the same setup.
- The first closing break resolves all surviving variants (confirmed or
  blocked), including failed proxy requirements and current market checks.
  Confirmed/blocked/cancelled/expired or initially rejected variants cannot
  rearm on the same setup. The existing M001 detector controls subsequent
  distinct setups.
- Formation time + three minutes is exclusive at expiry (M001 semantics:
  a close at that boundary cannot confirm). Explicit `advance` can expire a
  silent stream, but no independent timer or live watchdog is implemented.
  Full suitability must pass at formation and confirmation, not continuously
  throughout every interim quote. Invalidation and quote discontinuity are
  monitored on supplied observations only.

## Validation

`tests/test_pullback_confirmation.py`: reflected sides, no quote-only or
high-touch confirmation, formation gate/inside-level checks, no resurrection,
bar and quote invalidation, strict first-break proxy ablation, stale/current
quote and spread checks, delayed formation, quote discontinuity and explicit
silence, missing-minute and exact expiry boundary, session recheck, invalid
input rejection and deterministic prefix evidence. Parent synthetic tests
remain unchanged. No real historical records evaluated.

## Next

M005: model executable quote-side stop/target/time/momentum exits, protective
stop precedence, cost-aware sizing and adverse gap handling, with fixed
candidate definitions and conservative latency/expiry. M006 verified as-of
news; M007 loss-rule hypothesis; M008 preregistered comparison with qualified
data and independent trial custody. No authorization or runtime integration.
