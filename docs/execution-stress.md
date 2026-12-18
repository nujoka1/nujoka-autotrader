# AT-019D: Offline execution-cost stress

Run a complete development month of verified warehouse and M15 mid candles
through 24 independent simulator states sharing one tick stream. The original
four breakout definitions are frozen. EXP-002-STRESS is represented exactly
by EXP-002/COMMISSION; it is not an additional independent strategy.

| Scenario | Extra commission (round trip, points) | Extra slippage (each fill, points) | Extra latency (ms) | Extra spread (points) |
|---|---:|---:|---:|---:|
| BASE | 0 | 0 | 0 | 0 |
| COMMISSION | 10 | 0 | 0 | 0 |
| SLIPPAGE | 0 | 3 | 0 | 0 |
| LATENCY | 0 | 0 | 400 | 0 |
| SPREAD | 0 | 0 | 0 | 10 |
| COMBINED | 10 | 3 | 400 | 10 |

Increments are **hypothetical, not calibrated to a broker**. Default baseline
costs remain unchanged. An additional ten spread points lowers the bid and
raises the ask by five points each, leaving the historical midpoint and
signal-generation candles unchanged. The original entry spread cap and entry
expiry remain fixed. The same causal order state machine applies each
scenario to entries, stops, targets and exits. A stressed run need not have
the same trades as the baseline.

Example, after data preparation (run from an isolated workspace; do not
interrupt existing acquisition or research jobs):

```bash
python -m autotrader.execution_stress \
  --month 2016-12-01 \
  --warehouse-root data/parquet/EURUSD \
  --candle-root data/candles/EURUSD \
  --output reports/stress-v1/2016-12.json
```

The new JSON file contains actual trades, input checksums, implementation
fingerprint, scenario definitions, net/marked results and deltas versus each
strategy's BASE outcome, including closed trades, expired entries, pending
orders and open positions. Publication is exclusive; existing output is never
overwritten. The output is separate from scheduler/registry-owned receipts.
No broker access, account orders or live execution occur.

Break-even extra cost on the realized fixed trade sample equals positive
or zero net expectancy in points per closed trade; null means no closed
trades or negative expectancy. It is not a break-even spread or latency
threshold and is not a prediction. The simulator assumes fills at eligible
quotes with deterministic slippage; queue depth, partial fills, network
outages, liquidity shocks, financing charges and real broker execution are
not modeled. Larger adverse costs may change the trades and may not
monotonically change realized P&L. Monthly states reset and no capital
accounting or calendar reconciliation is claimed.

The 24-state pass is more computationally intensive than the five-state
research pass. Real-month runtime and memory must be measured before fleet
scaling. The scheduler's implementation fingerprint changes with this source
revision; use a fresh scheduler report root when upgrading, not the existing
pilot. Stress reports are not AT-019B registry receipts.
