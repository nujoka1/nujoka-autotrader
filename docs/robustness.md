# AT-019F: Bounded parameter sensitivity and rolling assessment

Research only, with the original two bidirectional breakout definitions.
The four other experiment identifiers are not independent grid dimensions.

Each definition has its center (lookback 20, stop 100 points, target 200 points)
and six one-factor variations: lookback 15/25, stop 75/125, target 150/250.
Each of the 14 definitions runs with normal modeled costs and the AT-019D
combined stress (extra commission 10 points, extra slippage 3 points per fill,
extra latency 400 ms, extra spread 10 points). These are hypothetical
increments, not calibrated broker data. One shared pass updates 28 independent
states per month; no strategy parameter is changed in the existing registry.

Run one month from the isolated research workspace:

```bash
python -m autotrader.robustness month \
  --month 2016-12-01 --warehouse-root data/parquet/EURUSD \
  --candle-root data/candles/EURUSD \
  --output reports/robustness-v1/2016-12.json
```

Repeat for the contiguous development months. The new monthly files include
full trades, input fingerprints, the complete grid and cost parameters.
Exclusive publication prevents accidental overwrites; completed months need
not be replayed during assessment. Computation and memory of a real month
are not yet benchmarked.

After at least 30 months using the default 24-month training / 6-month
assessment windows:

```bash
python -m autotrader.robustness evaluate \
  --source reports/robustness-v1 --start 2016-12-01 --end 2019-06-01 \
  --output reports/robustness-assessment-v1.json
```

End is exclusive. Training windows roll forward by the assessment length.
Assessment windows are nonoverlapping. Only training BASE realized net
points score candidates, with at least 30 closed trades by default; cash wins
nonpositive scores and ties, then the center wins equal positive scores.
The same selected definition is evaluated under both baseline and combined
stress. Fixed center definitions and cash supply benchmarks for the same test
months. A later fold may use earlier assessed months as training. The report
explicitly lists any incomplete unused tail.

Every monthly report must have exactly the expected candidates, costs, dates,
consistent data fingerprints, valid trade arithmetic and the same implementation
fingerprint. The evaluator reads the file bytes and records their hashes; it
does not have signed scheduler receipts, rehash historical raw inputs or
authenticate externally altered reports. Use a quiescent trusted report root.
The monthly publisher does recheck manifests and replay inputs.

Full-range parameter comparisons are descriptive, not independent validation.
The positive-training/nonpositive-assessment fold count is a degradation
warning, not statistical proof of overfitting. The one-factor grid does not
measure parameter interactions, multiple-testing corrections or confidence
intervals. Repeated tuning after inspecting development assessments can
overfit them. No final holdout is accessed (2025 onwards); prior exploratory
use means untouched holdout status must be independently established.
Monthly resets and closed-point sums are not continuous account returns.
No calendar reconciliation, capital accounting or live strategy acceptance
is claimed. Keep the existing running services on their current revision.
