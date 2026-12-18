# AT-019G: Development screening, not trading authorization

The read-only assessor derives metrics from complete AT-019F monthly files
rather than an editable aggregate summary. It uses the fixed 24/6 windows and
30-trade training minimum. The versioned development screen requires:
four full assessment folds (24 months), at least 200 closed trades under
each cost condition, positive realized net, pooled profit factor at least
1.10 baseline and 1.00 combined, positive folds at least 2/3 baseline and 1/2
combined, net points at least the stitched closed-trade drawdown, and no
unresolved monthly open positions. Undefined profit factor fails.

```bash
python -m autotrader.research_acceptance \
  --source reports/robustness-v1 --start 2016-12-01 --end 2020-12-01 \
  --output reports/acceptance-screen-v1.json
```

Thresholds are engineering screening defaults, not empirically calibrated
limits, statistical significance or personalized financial advice. Sample
or unresolved-position failures produce insufficient evidence; otherwise any
failed performance gate produces screen failed. Passing only establishes a
development screen pass. Every output remains not accepted, with explicit
independent evidence blockers. No CLI flag can enable live trading.

Independent calendar/raw reconciliation, a demonstrably untouched holdout,
continuous capital/risk accounting, broker cost/recovery validation and
statistical uncertainty/multiple-testing assessment are outstanding. The
source files are trusted isolated research artifacts, not signed receipts.
No historical evaluation has been performed by implementing this module.
