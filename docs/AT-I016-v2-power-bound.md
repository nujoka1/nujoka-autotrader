# V2 feasibility analysis (not simulation evidence)

For the registered Gaussian AR(1) scenario phi=0.6, marginal variance 1,
innovation SD=0.8, and additive persistent observed mean shift -0.5
starting at observation 51, an oracle knowing the onset and true parameters
has standardized innovation mean changes -0.625 at onset and -0.25
for the subsequent 49 observations. The squared Gaussian separation is
0.625^2 + 49*0.25^2 = 3.453125.

Under the null, the probability of an alarm anywhere in 200 observations
must be at most 0.05. Before onset the null and alternative have identical
laws. Conditional on survival through observation 50, the null probability
of an alarm by observation 100 is at most 0.05 (indeed if prealarm probability
is p, it is at most (0.05-p)/(1-p)). Future Gaussian innovations are independent
of pre-onset history and survival. The conditional likelihood ratio therefore
has the same Gaussian separation, even allowing randomized decisions based
on pre-onset history. Neyman-Pearson bounds the conditional power by
Phi(sqrt(3.453125)-Phi_inverse(0.95)), approximately 0.584.

This is below the registered population target of 0.80. The confidence-bound
gates are finite-sample decision rules, not logical guarantees about population
rates. A chance empirical pass cannot remove the theoretical incompatibility.
The bound applies to causal detectors under this particular registered model,
not arbitrary market processes. No evaluation seeds or market data were used.
Do not relax gates, promote a candidate, or reinterpret this as calibration
output. Preserve the already-running V2 calibration as negative or diagnostic
evidence, and require separate review of any future acceptance protocol.
