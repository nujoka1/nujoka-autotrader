# AT-020A: Purged machine-learning development benchmark

Extends the existing deterministic logistic model and five causal M15
features. Labels indicate whether the next four closed bars' midpoint
movement exceeds a fixed 20-point proxy cost. This is a binary proxy,
not an executable trade or return label. Samples spanning a missing candle
are discarded by the original feature loader; months are independently reset.

```bash
python -m autotrader.ml_walk_forward \
  --source data/candles/EURUSD --start 2016-12-01 --end 2019-06-01 \
  --output reports/ml-proxy-v1.json
```

Default rolling windows are 24 months train / 6 months assessment. The
training scaler and fixed logistic optimizer (50 epochs, learning rate
0.05, L2 0.01) are fit anew using only earlier training rows. Strictly
purge labels ending on or after a train or assessment boundary. No model
or threshold is selected using the assessment results. No development
months after 2024 are accepted; untouched holdout status is not established.
Incomplete trailing windows are listed, not silently treated as assessment.

For each fold and pooled nonoverlapping assessment predictions: confusion
matrix, precision, recall, specificity, balanced accuracy, log loss, Brier
score and ten fixed calibration bins. Compare against training prevalence
and always-negative baselines. Both training classes and nonempty test
samples are required; undefined class-specific scores are null. Test
class imbalance, sample size, autocorrelation and calibration remain
interpretation constraints, not solved by accuracy.

Candle checksums and implementation fingerprint are recorded. The candle
loader verifies files against manifests, but not raw tick parity/calendar
coverage. No live order integration, probability-to-trade conversion,
transaction simulation, external validation, trained-model acceptance,
or uncertainty intervals are claimed. Real-month resource use is not yet
benchmarked. This is a research benchmark, not a deployable predictor.
