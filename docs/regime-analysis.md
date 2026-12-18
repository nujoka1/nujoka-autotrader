# AT-019E: Causal market-regime attribution

Run a complete development month through the AT-019D stress matrix, then
attribute every closed trade to the last available M15 candle close at its
actual entry time. This is descriptive research, not a strategy modification
or a fitted classifier. The original EXP-002 regime filter remains unchanged.

```bash
python -m autotrader.regime_analysis \
  --month 2016-12-01 \
  --warehouse-root data/parquet/EURUSD \
  --candle-root data/candles/EURUSD \
  --output reports/regime-v1/2016-12.json
```

Use a fresh output file in an isolated research workspace. The command runs
the full 24-state stress replay; it is not a cheap analysis of the legacy
pilot. It uses exactly the replay's hashed M15 input, verifies the candle
hash again after attribution, and publishes a separate exclusive JSON file.

## Classification

- Labels become available at candle close, not at candle open. A trade is
  assigned using the expected most recent close; no forward-filling when a
  candle is missing. Until 60 consecutive true ranges exist, labels are
  unknown. A gap resets the history. There is no future-candle dependency.
- Trend is bull, bear or range. Direction uses the last 20 changes in close,
  path efficiency of at least 0.5 and displacement of at least twice the
  recent mean true range. This is a heuristic, not market ground truth.
- Volatility is low (20-range mean at most 2/3 of the 60-range mean), high
  (above 3/2), or normal. Zero reference range is treated as normal. Trend
  and volatility can coexist, e.g. bull/high. Transition means a change in
  either known label from the immediately previous close.
- Observed close counts describe candle coverage, not elapsed market time.
  Missing calendar intervals have not been reconciled.

Every dimension includes unknown and empty cohorts. Each closed trade is
counted once per dimension; the joint dimension combines trend and volatility.
Per-cohort metrics include trade count, realized points, win rate, pooled
profit factor, expectancy, filtered closed-trade drawdown, fixed-trade costs
and actual stress scenario deltas. Null ratios are undefined on their
respective sample. Open positions are not counted as closed trades; their
unrealized outcomes remain in the underlying stress report.

The baseline and stressed cohorts can contain different trades, not matched
counterfactual executions. Filtered drawdown is not continuous account
drawdown. Small samples are not statistically reliable. Do not treat
descriptive buckets as an optimized regime rule or proof of an edge.

This tool runs monthly development research only. It does not aggregate
regime cohorts across months, reconcile the calendar, account for capital,
or authorize live trading. The heuristic thresholds are uncalibrated.
A source revision changes the scheduler fingerprint; do not repurpose the
running pilot report root.
