# Signed synthetic EURUSD multi-session replay

The series exercises four separately signed opportunities on one USD 2,500
generated account and one open loss journal per scenario. The dates and paths
are deliberately scripted. There is no path or buffer argument for market data.
No real calendar, source qualification, broker or positive authority is involved.

## Time and price handling

The registered templates are moved to four increasing UTC sessions. The
synthetic news timeline is generated at the shifted formation time. Each
in-memory monthly partition goes through the existing Parquet reader and
exact generated row comparison. The signed evidence identifies the schedule,
partition hashes, counts, PyArrow version, gaps and duplicated prints.
Only the active window contributes to the M1 candle comparison.

Identical quotes at the same millisecond contribute all prints to candle
activity while producing a single executable quote. Conflicting quotes at
one timestamp are rejected before simulation. Source ordering alone cannot
resolve execution priority in the current strict-clock engine. Reversed time
and missing minutes inside the warm-up or trading window reject the case.
The final unconfirmed candle is never flushed into the strategy.

The second opportunity starts with a flat Friday prelude after the previous
close. It has one missing minute and a gap to Monday across the January to
February boundary. The replay records the gaps and discards prelude state.
It never treats silence as proof of market closure. A complete new warm-up
is required. Neither prices nor empty candles are inserted to bridge gaps.

## Reproduce

Use the repository warehouse dependencies and OpenSSL on Linux.

    REQUIRE_WAREHOUSE=1 python -B -m unittest discover -s tests -p 'test_pullback_series.py' -v

The test harness supplies four distinct empty private runtime directories,
a fresh journal and a dedicated capital reference initialized with both
warehouse_fixture=True and series=True. paper_fixture.run_series asks the
test harness for a signed envelope per plan. It checks every completed
receipt against its externally retained pins before advancing. The callback
must acknowledge retention. On interruption keep all roots and pins for
review. There is no automatic restart, release, repair or retry. Test keys
and in-memory acknowledgments do not establish independent human review
or durable external custody.

## Limits

Each opportunity begins flat after an independent warm-up, on a distinct
day. The accounting, realized peak, drawdown, consecutive losses and latch
persist. Signals, pending entries and positions do not span sessions.
The runner exercises a target, two stops and a blocked opportunity. It is
not a continuous scanning backtest or a test of profitability. Same-day
reentry, open exposure across gaps, different prices sharing a timestamp,
unbounded streams and actual monthly history remain outside this contract.
The existing single-case warehouse protocol remains unchanged.
