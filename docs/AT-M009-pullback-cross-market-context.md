# AT-M009 — synchronized cross-market context (synthetic only)

## Purpose and limits

Test a fixed additional EUR/USD continuation filter against the same
AT-M008 primary strategy without context. The acquisition/qualification
tickets are still independent: no QDM output, historical files, 2025+
payload, broker, market API or trading runtime are used. The five supplemental
FX symbols match the approved QDM-context acquisition list, but a generated
fixture label is not source authenticity, completeness or licensed-data
qualification. XAUUSD is deliberately not included in this FX-only hypothesis.

## Proposed causal contract

Policy SHA-256:
`07c16ba9260a7d8179a7c5b084dba84e9681efdf762d3441c7753067f9ddca04`

| Instrument | Native quote points / price unit | EURUSD direction proxy |
| --- | ---: | --- |
| GBPUSD | 100,000 | + |
| AUDUSD | 100,000 | + |
| USDJPY | 1,000 | - |
| USDCHF | 100,000 | - |
| USDCAD | 100,000 | - |

Bar price is doubled native quote points. No mixing raw prices or pips
across instruments. Each observation is a typed, immutable generated M5
close with exact aligned UTC close time, distinct availability timestamp,
positive integer close price on its own scale, completeness flag and
canonical content fingerprint. Only development-boundary observations may
enter. The tracker retains at most two bars per symbol.

At every selected formation, confirmation and pending-entry observation:

- Each of the five symbols must have the exact most recently completed UTC
  M5 bucket and its immediately preceding bucket. Both must be marked
  complete and available at the decision; no partial candle, nearest
  future match, forward fill, stale bucket or gap is permitted.
- Both publication delays must be at most 30 seconds. This is a
  deliberately conservative, **uncalibrated fixture assumption**.
  At a new five-minute boundary the previous bucket is immediately stale;
  entry abstains until the new bucket's complete evidence is available.
- Normalize by (last - previous) / previous with exact rational arithmetic,
  multiply by the declared common-USD orientation, and count only the
  direction of the result. At least three of five votes must agree with
  the intended EURUSD side; zero moves are neutral. This sign-only
  majority is a hypothesis, not an expected correlation, fitted beta,
  diversification guarantee or proven edge.
- Timestamp regression, duplicate/revised/reversed buckets, invalid typed
  records or out-of-bound observations latch a context input fault.
  Missing/stale/incomplete/late coverage is unverified, never a partial
  majority or an automatic fallback to the context-free control. The
  rejected isolated execution case cannot revive.
- Context bars are fed by availability time; same-instant context receipts
  precede primary observations under the registered tie convention.
  The tracker clock advances with primary events even when no context
  assessment occurs. No future receipt may backfill an earlier decision.

The existing M003–M007 market, news, loss and sizing gates remain unchanged
and take precedence. Context can only restrict previously permitted
synthetic entries. At open/exit, no context assessment is called; malformed
or stale context cannot block an existing protective exit. Exact per-stage
context evidence is retained alongside the inherited journal evidence.
This is not live execution, a production data synchronizer or independent
availability proof.

## Paired fixture research

`pullback_context_research.prepare_registration()` produces the manifest
and exact digest binding the M008 registration, fixed 10-scene pattern
schedule, primary tapes, generated context tapes, source hashes, tie order
and both policy identities. The exact digest is required by
`run_registered()` before replay. The caller must independently retain
and review the digest for any future historical research; the fixture
manifest does not establish preregistration chronology or signed custody.

Two arms (no-context primary; same primary plus context gate), three
M008 cost/timing scenarios, ten generated scenes, 60 evaluations /
30 matched pairs. Both arms use identical EURUSD, calendar, account,
risk and cost/timing inputs within each scenario and independent count-only
journals. No-context intentionally does not consume the context stream.
The context pattern varies by fixed scene, including aligned, 2-of-5
opposed, missing symbol, stale, 3-of-5 mixed and after-formation late
availability. One scene leaves open exposure through a later stale
context period. This is designed diagnostic data, not historical market
correlation or economic publication evidence.

The report pairs all opportunities by primary and context tape hashes,
retains reasons and exact realized dollar deltas (including negative
results), and reports the inherited year/regime/session/split after-cost
metrics per arm. Abstention has zero realized contribution; unresolved
exposure, reservation or input/journal failure during entry accounting
cannot be scored as cash. An unverified but terminal context abstention
is a valid tested gate outcome, not an unresolved trade. Partial pairs
invalidate comparative deltas. No ranking, strategy selection, statistical
inference, or promotion is permitted.

## Verification

`tests/test_pullback_context.py`: fixed policy, scale and orientation,
long/short/neutral votes, missing/stale/unsynchronized/noncontiguous
and incomplete bars, exact publication and bucket boundaries, future and
retroactive receipt rejection, duplicate/revision fault, restricted and
wrong-type rejection, formation/confirmation/pending gate failures,
protective exit independence, 60 registered paired evaluations, cash
contribution vs unresolved exposure, and exact negative-delta retention.
Existing M008 fixture tests are retained unchanged.

Main risks: real broker/Dukascopy bar timestamps, true availability,
receipts and coverage remain unverified; no measured cross-market alpha;
sign-only rules ignore magnitude and macro/regime-dependent relationships;
all-five completeness may sharply reduce coverage; closed-trade additive
drawdown excludes intra-trade equity. No real context qualification, signed
registration, calibrated latency or acceptance claim. Future independent
research must compare against the context-free control, using only approved
development data, before the filter can influence any eligible candidate.
M010 may proceed on an offline acceptance contract; candidate selection
and holdout opening remain blocked pending actual independent evidence.
