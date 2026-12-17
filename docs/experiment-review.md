# AT-019C — Cross-month experiment review

The offline evaluator reads a selected contiguous development window
(December 2016 through December 2024 inclusive) from an AT-019B scheduler
report root. It never launches a replay or writes to the scheduler's artifacts.
No broker connection is used. It lives in `scripts/` rather than adding a
top-level `autotrader/*.py` source file, preserving the scheduler's existing
implementation fingerprint. Only review receipts actually written by AT-019B
or a compatible revision; legacy `research-v1` reports cannot be retroactively
registered.

Once a registry-backed report root has two or more completed months, select the
first and last completed months explicitly. Example (adapt the paths/months to
the actual receipts):

```bash
python -m scripts.experiment_review \
    --root reports/research-v2 \
    --first 2016-12 --last 2017-01
```

The output is JSON on standard output; redirect to a new file outside the
report root for a persistent review. Reading a single month is also supported.
Missing months, absent receipts, missing/changed database records, changed
report hashes, mismatched candidate datasets or inconsistent accounting fail
closed. The evaluator captures the selected SQLite rows in a single short
read-only query, then closes the database before validating report bytes.
It verifies scheduler identity and selected receipts before and after the
review. Append-only progress outside the chosen window is not an error.
It does not change existing scheduler reports or rehash the underlying
warehouse and candle files.

## Interpretation

- Each of the five frozen candidates remains separate, including the actual
  stress replay. Every selected month must have the complete candidate set on
  the same local dataset and under the selected implementation fingerprint.
- Realized points pool **closed** trades, and marked points include month-end
  open positions. Profit factor uses pooled winning/losing closed-trade points,
  not an average of monthly ratios. It is null when there are no losing trades,
  with a status distinguishing no trades from no losses. Expectancy and win rate
  use total closed-trade counts. No capital, currency profit or annualized
  returns are inferred.
- Worst monthly marked drawdown and drawdown of the additive month-end marked
  path are separate descriptive measures. Neither is continuous cross-month
  capital drawdown. The independent monthly replays reset positions rather
  than carry them forward.
- Extra cost sensitivities hold existing closed fills fixed; actual stress
  results are shown separately. The cash reference contributes zero points.
- The output retains the exact configuration, implementation fingerprint,
  selected report checksums, shared dataset evidence, and run/result IDs.

These are **development observations**, not out-of-sample evidence or a
strategy-selection rule. Independent source completeness, calendar/session
reconciliation, real fill fidelity, capital accounting, and trading
qualification remain unverified. Never interpret this review as a live trading
recommendation or deploy based on its metrics alone.
