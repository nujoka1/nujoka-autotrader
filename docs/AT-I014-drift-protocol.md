# AT-I014F — Sequential deterioration research protocol

Status: proposed synthetic research protocol, not calibrated or approved for trading.
Do not inspect restricted holdout data. No automatic retraining, rearm or risk relaxation.

## Endpoint and comparators

Primary endpoint: realized net round-trip P/L divided by frozen pre-entry planned risk, including spread, commissions, slippage and financing, for completed reconciled trades. Unknown exposure, missing costs, zero planned risk and incomplete observations are safety faults, not zero-return samples. Preserve availability time and unique trade identity. Report no-trade periods separately. This endpoint is conditional on execution and cannot alone detect opportunity starvation.

Compare a one-sided lower-mean CUSUM against a fixed-window mean diagnostic and a no-alarm comparator. SPRT is deferred because its simple-hypothesis likelihood and independence assumptions are not established. Freeze reference mean and scale on development-only data; never update them from the monitored stream.

## Synthetic pilot (proposed, freeze before running)

- Standardized increments x=(net_R-reference_mean)/reference_scale; require positive finite reference scale.
- CUSUM S_t=max(0,S_(t-1)-x_t-0.25), S_0=0; alarm when S_t>=h.
- Candidate thresholds h in {4,6,8,10,12}; fixed-window comparator 20 observations, candidate standardized mean thresholds {-0.25,-0.5,-0.75,-1}.
- Horizon 200 completed trades. Primary null: stationary mean zero, unit variance. Stress nulls: Gaussian AR(1) with phi=0.3 and 0.6, standardized Student-t with 5 degrees of freedom, and AR(1) with standardized t innovations. Initialize AR(1) with burn-in 1000. Separate stress scenarios; no pooling to hide failures.
- Planted alternative: permanent mean shift -0.5 reference standard deviations after trade 50; secondary shifts -0.25 and -1.0. Also report transient shift for trades 51–70.
- 10,000 independent paths per scenario and split. Calibration seeds 14001–14005; independent evaluation seeds 24001–24005, one per null family, with explicit RNG/version and scenario-specific substreams recorded. Freeze exact generator and trial manifest before execution.
- Calibrate smallest threshold satisfying upper one-sided 95% binomial confidence bound <=5% probability of any alarm over 200 trades for every specified null scenario. For simultaneous claims across five nulls use Bonferroni-adjusted one-sided 99% bounds. If no candidate passes, report inconclusive; do not expand grid after seeing evaluation.
- Evaluate frozen threshold once on independent seeds. Report false alarm fraction and confidence bounds, pre-shift alarm fraction, detection probability within 20 and 50 post-shift trades conditional on no pre-shift alarm, and censored detection delay. Proposed minimum detection probability within 50 trades: 80% for primary -0.5 shift, with lower one-sided 95% bound >=80%; stress alternatives reported separately. No deletion of non-detections.
- Fixed-window comparator receives the same calibration and evaluation budget. No claim of superiority without paired uncertainty analysis and preregistered comparison.

## Operational limitations

Trade-index delay is not wall-clock delay. Sparse trades, changing regime mixture, correlated positions, reference estimation uncertainty, heavy tails and selection effects can invalidate calibration. The synthetic experiment assumes known reference moments; a later development-only experiment must include estimation uncertainty, chronological block resampling and independent validation. No finite-horizon false-alarm result implies perpetual monitoring control. Multiple monitored strategies require a separate family-wise error budget.

Any alarm is a diagnostic stand-down reason only; no order or flatten action. A missing observation or storage fault cannot clear an alarm. Actual performance drift cannot be inferred from these synthetic paths.

## Required artifacts

Frozen manifest with code revision, RNG, seeds, scenario definitions, candidate grid, metrics, thresholds and acceptance rules; calibration and independent evaluation receipts; all attempted trials; exact confidence interval method; failure and inconclusive outcomes. No empirical results claimed by this document.
