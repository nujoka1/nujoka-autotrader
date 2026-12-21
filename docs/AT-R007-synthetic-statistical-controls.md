# AT-R007 — Preregistered synthetic statistical and replay controls

Offline fixture-only stacked draft on PR #51 (4c7569cb4ab8d02e5aa79db2236c5fa8a1f089ca).
Protocol frozen in first branch commit a5177f5c28b86b81aac29e3ee6968d9f78feb0bf
before executing the new fixture, at SHA-256
47823001b7c9d3800269f7adeb5590b11e16c2b8e8c1a0e6679f851a735b5f53.
No parameter tuning followed the control results.

## Design

- 72 generated, independent reset episodes; 4 chronological folds with 16
  earlier training, 2 purge, 12 test and 2 intervening embargo episodes
  (last fold ends at 72). Previously embargoed slots are excluded from
  subsequent training. Prior test observations may enter later training,
  as in rolling walk-forward. The 48 test episodes do not overlap.
- The feature bit occurs before the later price path is constructed; the
  planted candidate uses that intentionally perfect synthetic predictor.
  The uninformed candidate uses a separate independent pseudo-random bit.
  Both share each scenario's tick path; cash is the zero benchmark. This
  is an artificial test generator, not a proposed trading strategy.
- Existing tick_execution.replay is executed independently for side -1,
  +1 and cash for each episode and each of two frozen scenarios: 432
  actual replay attempts. Each result remains in the receipt, including
  expired, open, pending, losing and zero-trade episodes. The stress
  scenario changes executable quotes, latency, slippage and explicit
  commission and includes missing quotes, spread-blocked entries and
  truncated episodes. Stress is a rerun, not a post-hoc P&L subtraction.
- Training scores use only prior baseline-marked points, ties go to cash
  then uninformed. Selected-candidate out-of-sample scores are descriptive;
  the inference family is all four fixed candidate/scenario comparisons,
  not the post-selected winner.
- The conditional directional coin-flip randomization null is assignment
  independent of generated future path; compare observed marked total to
  1023 fixed-seed random direction assignments using the actual per-side
  counterfactual replays. Count ties against rejection, use plus-one
  Monte Carlo probability and Bonferroni across all four comparisons.
  The test is valid for the stated synthetic assignment design, not a
  general market-edge, mean-expectancy or adaptive-selection significance
  test. The 1024-draw nonoverlapping block-bootstrap lower percentile
  (12 blocks of 4, kept within the four test folds) is descriptive;
  no calibrated general market coverage claimed. Controls detect only if
  marked total and bootstrap lower total are positive and adjusted
  randomization p is at most 0.05. New synthetic test settings are not
  modifications to existing strategy or acceptance thresholds.
- Exact canonical replay receipt has every attempt and explicit results,
  frozen protocol and fixture hashes. The external expected digest is
  required for verification; it is not authenticated origin or an
  independent immutable trial registry. A failed replay aborts the family
  instead of omitting it. No historical reader, broker, CLI file input or
  runtime permission is provided.

## Observed result (48 held-out synthetic episodes per comparison)

| Candidate | Scenario | Marked points | Bootstrap lower total | Adjusted p (numerator / 1024) | Detected |
|---|---|---:|---:|---:|---|
| Uninformed | Baseline | -292 | -992 | 1024 | No |
| Uninformed | Stress | -820 | -1620 | 988 | No |
| Planted | Baseline | 2928 | 2928 | 4 | Yes |
| Planted | Stress | 2420 | 2220 | 4 | Yes |

Both stress comparisons retain 35 closed, 5 open and 8 expired episodes.
Fixture hash: 429219c5269b9a485fb0c782d8a5c5938f7178495296124cdee8c0850f92fc25.
Canonical receipt SHA-256: 330ec82d1eb27f857d4d4b699ddc327c145b796c21eaf9133f29db57cc6a3dcf.
13 new test methods passed and 8 existing tick engine test methods passed
locally (21 total). Full CI pending at publication.

## Limits / remaining work

One frozen synthetic control family is a regression check, not calibrated
type-I error, power or general statistical validation. A correct planted
positive result is intentionally artificial and does not prove profitability.
The replay uses existing one-unit marked points; it is not capital-aware and
does not yet exercise the R006 fixed-fee/financing stress envelope or
portfolio margin on every tick. Real-market chronology, source qualification,
independent trial custody, complete experimental search history, yearly/regime
attribution, dependence-aware inference, null simulations across a separately
registered seed family, broker data and full-development-period stress remain
pending. Do not open sealed data, claim a selected strategy or enable orders.
All existing tests, historical results, default costs and live acceptance
thresholds remain unchanged.
