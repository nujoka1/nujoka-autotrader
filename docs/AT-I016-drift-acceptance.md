# AT-I016 — Offline statistical drift detection

Status: proposed acceptance contract, no calibration performed.
Parent: c1cea04fc0388a7e5171781be5ae5b57cdfcfb0e.

## Boundaries
Synthetic data only. No reserved data, broker, order, live authorization or acquisition changes.
A detector is diagnostic, never an admission authority. Existing halt cannot be cleared.
Input is completed, reconciled, net-of-cost realized R, with frozen positive reference scale and reference mean. No open-trade mark, gross profit, or future observations.

## Stages
1. Freeze protocol, generator, parameter grid, seeds, metric definitions and acceptance rules before running simulations.
2. Implement typed chronological observations and deterministic lower-tail CUSUM and rolling mean; reject missing/conflicting identities, nonfinite input and unknown reference.
3. Calibrate on independent synthetic paths, evaluate once on disjoint seeds. Use 200 observations, 10000 paths per scenario/split, Gaussian iid, Gaussian AR(1) phi .3/.6, standardized t5 iid and AR(1) phi .3 with standardized t5 innovations. Burn-in 1000 for AR. Standardize innovations and stationary variance. Shift starts at observation 51. Primary shift -0.5 reference standard deviations; secondary -.25/-1 and transient 51–70.
4. Report pathwise false alarm, pre-shift alarms, conditional detection within 50 observations, censored delay, confidence bounds and sample denominators. CUSUM k=.25, h in 4,6,8,10,12; rolling 20 thresholds -.25,-.5,-.75,-1. Select smallest CUSUM h satisfying simultaneous null bounds; no passing candidate means inconclusive, not threshold relaxation. Freeze exact seed mapping, RNG version and confidence procedure in executable manifest before simulations. Rolling detector is comparator only; combined alarm rule requires separate calibration.
5. Integrate deterministic diagnostic receipts with halted persistence, reject replay conflicts and reference changes. Test restart, duplicates, missing observations, reference mismatch and alarm persistence.
6. Run offline and both warehouse CI jobs; record exact revision and results.

## Acceptance
Primary null: upper one-sided 99% exact binomial bound <= .05 in each of five null scenarios (Bonferroni family coverage >=95% for a fixed candidate). Selection uses calibration only; independent evaluation of selected candidate repeats null gate. Primary detection: lower one-sided 99% exact binomial bound >= .80 within 50 observations conditional on no pre-shift alarm, for each of five primary shift scenarios. Report unconditional detection and pre-alarm rates as well. No eligible paths means inconclusive.
Finite-horizon false alarm is not perpetual false alarm control. Synthetic performance does not establish market edge, reference stability, or real-world detector performance. Reference estimation uncertainty and sparse trading remain separate gates.
