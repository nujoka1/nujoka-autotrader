# AT-M008 — fixed comparative synthetic research harness

## Status and scope

Draft fixture engineering only. This is not a registered historical trial,
a statistically valid estimate of edge, an approved candidate, or authorization
to trade. No historical payload, broker, warehouse, holdout, acquisition or
runtime access is provided. No prior risk parameters or protected tests changed.

## Frozen research proposal

Specification SHA-256:
`20e9255c0cba185b09356dfb11036b61ee0eb5affe7053678df63fca51b97f27`

Seven variants, three scenarios, ten scripted scenes: **21 cells, 210
case/control evaluations**. No full-factorial search or adaptive tuning.

| Variant | Difference from primary |
| --- | --- |
| Cash | No exposure, zero realized P&L |
| Primary | M003 London or New York, normal/high volatility; M004 close break; M005 fixed 2R/30-minute exit; M006 news; M007 count-only journal |
| Overlap | Require London/New York overlap only |
| High only | Require high volatility only |
| Activity range | Require close break and activity/range confirmation |
| Momentum exit | Add M5 momentum-loss exit |
| Two-loss latch | Keep count-only sizing and entry rules, but latch after two net losses |

Costs are explicit **synthetic assumptions**, not demo-calibrated estimates
and not new runtime defaults. Base uses the M005 synthetic test envelope.
Adverse costs use a wider observed bid/ask spread (+4 quote points), twice
the base slippage, commission and financing inputs, and twice the extra
sizing stress envelope (including fixed debits). Adverse timing uses the base
prices/costs but changes both entry and exit latency from 100 to 400 ms.
The simulator reruns sizing and actual simulated entry/exit, not a
post-processing cost subtraction. Stop-gap/additional stress components in
the envelope affect sizing; they are not automatically charged as realized
losses. The scripted price tape includes actual adverse movement and gaps.

All variants receive identical raw event and calendar bytes **within each
scenario**, including the cash control; the base/timing scenarios have the
same tape hashes. Diagnostic regime and session are derived causally from
the common tape at formation, not from outcomes. There are shared opportunities
across scenarios, not independent observations. The initial smoke test
showed latency did not alter prices and momentum exit coincided with the
target print; those diagnostic tape paths were strengthened before freezing
this fixture proposal. No historical result or strategy parameter was used.

Scene dates lie in the development boundary (2016-12 through 2024). Dates are
arbitrary generated UTC labels, not market observations or actual release
times. Development fixture partition: before 2021-01-01; validation fixture:
2021-01-01 to 2025-01-01 exclusive. No fit, no candidate selection, no
statistical holdout or claim that validation fixtures are unseen data.
State carries chronologically across the split; no loss-latch reset within
a run. Each case has an independently generated constant synthetic USD
account ($10,000), no compounding or portfolio exposure. The cumulative
realized equity curve is additive fixture accounting only.

## Registration and execution

`pullback_research.prepare_registration()` produces a proposal containing
the immutable candidate/cost/timing/scene specification, source-parent
commit, selected fixed Python source file hashes, Python version, policy
fingerprints (including session-rule identity), and exact generated tape
and synthetic calendar-receipt hashes. Its digest depends on the environment.
The caller must retain the expected digest before invoking the runner.

```python
from autotrader.pullback_research import prepare_registration, run_registered
proposal = prepare_registration()
# Offline synthetic example only; an external custodian must independently
# record and approve any future historical research protocol.
result = run_registered(proposal["registration_sha256"])
assert result["synthetic_only"] and not result["trading_authorized"]
```

The runner has no arbitrary candidate, dataset or path inputs, verifies the
exact registration before executing any case, uses temporary independent
fixture journals per variant/scenario, retains every case including failures,
and verifies source hashes again before producing a report hash. It does
not establish authenticated source-code execution, third-party custody,
independent preregistration chronology or signed trial approval.
The selected source-file hashes are diagnostics, not a complete environment
attestation. Reuse on real development history requires the separate
admission, independent registration and statistical protocols.

## Metrics and rejection

Exact rational arithmetic; ratio strings are numerator/denominator, USD
strings are decimals. Gross, commission, financing and net are retained.
Executable-side prices already incorporate spread/slippage. Net pips use
net USD / base units * 10,000. Net R uses initial entry-to-stop price risk in
USD (excluding costs) as denominator. Separately retain stressed loss and
its breaches. Realized maximum drawdown uses the chronological additive
closed-trade path starting at zero; subgroup drawdowns start at subgroup
zero, not full-equity prior peaks. No intratrade mark-to-market or
portfolio drawdown. Expectancy and profit factor with undefined denominator
are null, not fabricated zero/infinity. Zero-trade groups still retain
opportunities, reasons and realized zero.

All cells include per-scene receipts and aggregate overall, year, split,
regime and session. Pending entry, unresolved exposure, unresolved reserve,
or journal fault invalidates affected comparisons; partial realized receipts
remain visible, expectancy is null. Exception/registration failure aborts
rather than returning a valid comparison. No best-candidate ranking,
automatic selection, statistical significance or promotion. Sample sizes
are intentionally too small for inference. External baseline experiments,
bootstrap/deflation and actual full-history after-cost research are not run
here; those require registered, independently qualified development data.

## Evidence

`tests/test_pullback_research.py` exercises the frozen budget and spec hash,
registration mismatch before replay, restricted/unregistered scene rejection,
identical base/timing tapes, complete matrix and cash control, cost and
latency sensitivity via actual resimulation, exercised ablations/news,
loss latch across split, exact after-cost accounting and chronological
drawdown, group reconciliation, incomplete/duplicate receipt rejection.

Only synthetic evidence. AT-M009 can proceed with a synthetic availability
contract; real cross-market data must first be independently qualified.
