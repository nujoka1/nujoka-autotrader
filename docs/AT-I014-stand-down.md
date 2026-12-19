# AT-I014 — Offline performance monitoring and stand-down

Base: AT-I013 6f895ad3e7d5d85c9d20b5be6c93b026f5bc0d06.
Scope: synthetic diagnostics only; no broker, orders, automatic rearm or capital deployment.

## Acceptance contract

1. Audit existing risk gate, supervisor, journal and execution ledger; avoid a second authority for exposure.
2. Define typed, finite Decimal account and execution-cost observations with explicit UTC availability, monotonic sequence and provenance. Reject missing, stale, contradictory or future observations.
3. Evaluate daily loss and peak-to-current drawdown using equity including unrealized P/L. Provisional thresholds inherit the risk policy (1% daily loss, 5% drawdown). Missing trusted baseline requires stand-down. Day rollover must not clear a persistent halt.
4. Define execution-cost drift against a frozen, preregistered positive baseline, with explicit minimum sample and window. A 2x ratio is a provisional diagnostic, not a calibrated statistical guarantee. Missing evidence is inconclusive, never permission.
5. Research sequential drift detection separately: preregister null, effect size, dependence assumptions, false-alarm budget and detection delay; synthetic null/planted tests before empirical calibration. No adaptive risk relaxation.
6. Persist first halt and audit subsequent reasons; restart cannot rearm. Reuse AT-I013 deny-only interlock. No flattening or order dispatch.
7. Test threshold boundaries, zero/negative baselines, nonfinite values, stale and out-of-order data, rollover, duplicate/conflicting observations, restart and storage failure.
8. Open stacked draft PR and verify exact revision on offline and both warehouse CI environments.

## Exclusions and blockers

No restricted data access; no changes to acquisition or Quant Lab. Synthetic tests do not establish actual account state, cost calibration, detection power, broker safety or profitability. Independent release governance and authenticated execution-boundary enforcement remain unresolved. No live readiness claim.
