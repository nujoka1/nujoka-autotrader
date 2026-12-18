# AT-FI-001 — Intelligence gap audit
Baseline: 53ce18def3a26ceca1bd921465746b9c1d059504 (PR #11). Status: documented, closure pending full review and test execution. No trading authorization.
M0: no dedicated implementation identified; M1: foundation; M2: bounded offline functionality; M3: operationally validated. No M3 claims.

| Pillar | Level | Evidence / gap |
|---|---|---|
| Platform governance | M1 | broker_probe.py: read-only demo metadata; permission gateway missing |
| Alpha discovery | M1 | candidate_spec.py, strategies.py: hypotheses, no proven edge |
| Capital preservation | M2 | risk_gate.py, sizing.py: hypothetical admission, independent enforcement missing |
| Market selection | M0 | EURUSD scope; comparative selection missing |
| Temporal intelligence | M1 | calendar_audit.py: coverage, not certified session calendar |
| Macroeconomic intelligence | M0 | point-in-time releases and event restrictions missing |
| Regime detection | M2 | regime.py: causal M15 baseline, uncertainty and validation missing |
| Opportunity ranking | M1 | walk_forward.py: marked-point selection, not risk-adjusted ranking |
| Execution intelligence | M2 | cost_accounting.py, execution_ledger.py: hypothetical costs and simulated lifecycle |
| Portfolio intelligence | M0 | ledger enforces one active reservation; aggregate exposure missing |
| Position management | M2 | shadow_runtime.py: simulation only; broker recovery missing |
| Statistical validation | M2 | walk_forward.py, outlier_robustness.py: selection-bias and acceptance gaps |
| Microstructure | M1 | quote_state.py, calendar_audit.py: quotes and spread diagnostics; liquidity profiling missing |
| Adaptive intelligence | M0 | decay monitoring missing |
| Abstention | M2 | supervisor_policy.py, risk_gate.py: pure policies, independent enforcement missing |
| Resilience | M2 | service_watchdog.py, execution_ledger.py: local history watchdog and simulated ledger |
| LLM governance | M0 | no dedicated authority boundary identified |
| Continuous learning | M1 | ml_baseline.py, trial_registry.py: proxy labels and receipts, controlled promotion missing |

Totals: M0=5, M1=6, M2=7, M3=0. Preliminary classifications, not full repository certification.

Critical: risk and supervisor policies are not independent operational enforcement. Trial receipts are not an authorization boundary. Synthetic trial explicitly denies trading authorization. Broker costs are uncalibrated. ML labels are proxy movements, not executable net returns. Walk-forward selection uses marked points. Default risk policy may reject minimum position on $100; do not relax automatically.

Data boundary: development [2016-12-01,2025-01-01); intended holdout [2025-01-01,2026-09-01), untouched status not established; previously explored [2026-09-01,2026-12-01) quarantined. Apply compatible availability-time boundaries to new datasets. Do not read restricted data for research.

Specialized capabilities: extend existing opportunity, market structure, volatility, liquidity, anomaly, counterfactual, capital, uncertainty, self-evaluation and abstention foundations; add seasonal, intermarket, decay, exposure and expert knowledge capabilities.

Closure gates: review remaining source and tests; verify current integration revision and CI; map acceptance tests to all pillars; record unresolved findings. No live or demo orders, no Quant Lab modifications. No claim of profitability.
