# AT-I016 successor protocol proposal (not executable or approved)

V1 remains inconclusive_no_candidate. No operational reference admission.
This proposal uses no market data, broker access or V1 evaluation paths.

## Hypothesis
A frozen reference estimate of serial dependence may reduce false alarms
without destroying timely detection. This is unverified. AR residualization
can attenuate persistent mean shifts by (1-phi), so sensitivity must be measured.

## Proposed design
- Retain the five V1 null distributions, 200 monitored observations, 10,000
  independent paths per scenario per split, and shifts starting at observation 51.
- Generate an independent 500-observation reference segment per path from the
  same stationary null process, with 1000 burn-in observations for AR processes.
  Estimate mean, variance and lag-one dependence from reference only.
- Candidate A: standardize returns using frozen reference mean and estimated
  long-run scale s*sqrt((1+phi_hat)/(1-phi_hat)).
- Candidate B: standardize one-step residuals using frozen AR(1) parameters
  and reference residual scale. Carry the last reference observation into
  monitoring. Never fit on monitoring observations.
- Clip phi_hat to [-0.8,0.8] by registered rule; invalid/nonpositive scale is
  an inconclusive path, not a discarded sample. Report counts; any invalid
  path blocks qualification.
- Proposed CUSUM grid: k in {0.25,0.5}, h in {4,6,8,10,12,16,20}.
  Comparator: rolling 20 standardized returns, thresholds -0.25,-0.5,-0.75,-1.
- Select only from calibration null and primary shift results, using fixed
  ordering A before B, k ascending, h ascending among candidates meeting both
  gates. Report all trials, including failures.
- Independent evaluation: exactly one selected candidate, no retuning.
- Proposed disjoint seed namespace drift-v2; calibration bases 34001+i,
  evaluation 44001+i, SHA256-derived path seeds; reference and monitoring
  use separate domain labels with explicit stationary continuity.
- Preserve upper one-sided 99% exact binomial false-alarm bound <=0.05
  and lower one-sided 99% conditional detection bound >=0.80 for every
  primary scenario. Report prealarms, unconditional detection, censoring,
  and secondary shifts as in V1. Individual gates are not a joint 99%
  confidence statement.
- Block bootstrap is deferred to a separately specified diagnostic study:
  block length, reference sample size, resampling and calibration rules
  must be frozen before use. No bootstrap-based claims in this proposal.

## Before execution
Freeze exact estimator equations, reference/monitoring RNG continuity,
invalid-path accounting, candidate ordering, numerical implementation,
manifest and code hashes. Validate synthetic distribution and estimator
behavior; test against exact and independent numerical references.
Record cumulative trial inventory and single-use evaluation governance.
Do not run until executable protocol is frozen. No threshold or performance
claim is established. No trading authorization.
