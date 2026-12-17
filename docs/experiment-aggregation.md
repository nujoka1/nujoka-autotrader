# AT-019C: Multi-month experiment aggregation

This is a read-only offline analysis of complete registered development months.
It requires scheduler-index.json and experiment-registry.sqlite3 in the same
report root, with matching checksums and exact five-candidate receipts for each
requested month. Missing months, incompatible implementation/configuration,
changed reports and inconsistent closed-trade arithmetic fail closed. It does
not create missing receipts or rehash raw ticks, candle files or Parquet.
Use a quiescent registered report root or a consistent snapshot; this is not
a signed ledger or a transactional snapshot across SQLite and JSON.

Example (requires a root produced by the scheduler with AT-019B or later):

```bash
python -m autotrader.experiment_aggregation \
  --output reports/research-v2 \
  --start 2016-12-01 --end 2017-03-01
```

End is exclusive; development data only. JSON goes to stdout. The command
does not alter the source root or start a replay. Do not retrofit the legacy
three-month pilot with registry receipts. A scheduler code revision changes
its implementation fingerprint; use a fresh root for new scheduler runs.

## Interpretation

- Closed-trade net points are summed, and profit factor is pooled winning net
  points divided by absolute losing net points (null if no losing trades).
  Expectancy and win rate are trade-weighted; null when there are no trades.
- Monthly marked drawdown is the worst individual replay drawdown; stitched
  closed-trade drawdown tracks cumulative realized points in month/trade
  order, not a continuous marked-equity curve.
- Open positions and monthly marked points are reported per month; unrealized
  marks are not included in cumulative realized points. No positions, signals
  or indicator state are carried across months. Flat months break loss streaks.
- Extra costs are fixed deductions on already executed trades, not a new
  simulation of changed order fills. Cash is a zero-point reference.
- Points are EURUSD price units (0.00001), not dollars or percentage returns.
  No capital accounting, calendar reconciliation, out-of-sample acceptance,
  strategy approval or live trading authorization is implied.
