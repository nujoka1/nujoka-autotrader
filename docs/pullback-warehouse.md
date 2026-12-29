# Generated EURUSD pullback replay through the warehouse

This is an opt-in integration check for the primary momentum-pullback
strategy. It accepts registered synthetic scene and scenario numbers only.
It provides no CLI, historical data path, arbitrary input buffer, broker
connection or permission to run a historical study. The existing monthly
M15 breakout benchmark remains separate.

## What the replay exercises

1. Use the registered scene to author a single stream of synthetic bid/ask
   ticks. The original simulator supplied M1 bars separately from quotes.
   Its sparse quote stream cannot reproduce those candles. Emit open,
   opposite extremum and close for the generated warm-up bars, then use
   the scripted quote sequence around formation and execution. Insert
   explicit low, high and closing prints before the confirmation boundary.
   These are synthetic choices. They cannot reconstruct the order of
   intraminute prices from actual OHLC data.
2. Serialize in memory using the warehouse Parquet schema, UTC millisecond
   timestamps, integer price points and placeholder source volume 1.
   Decode with warehouse.iter_parquet_rows under the admitted month.
   Compare every decoded row to the generated input, including volume.
3. Feed quotes in strict time order. The first quote in the next minute
   precedes the prior completed bar at that observation time. It cannot
   contribute to the prior bar. The last bucket stays unconfirmed.
   Compare all closed midpoint bars, including counts, against the
   warehouse candle builder. Neither the comparison nor the Parquet
   digest is a feature input. Future prices are unavailable to strategy
   decisions. This bounded fixture prevalidates the complete input.
4. Sign the exact generated plan with both test keys. Bind the replay
   protocol, PyArrow version, Parquet bytes, event stream, calendar and
   implementation to the plan. Regenerate and check the scope before
   claiming an attempt. Reuse the existing news, sizing, supervisor,
   journal and recovery path. A rejected or incomplete run never grants
   execution authority.

## Reproduce

Install the repository's warehouse requirements in an isolated Linux test
environment with OpenSSL. From the repository root run

    REQUIRE_WAREHOUSE=1 python -B -m unittest discover -s tests -p 'test_pullback_warehouse.py' -v

The test harness uses temporary private directories and ephemeral keys.
Use the first warm-up bar's open_ms for the initial synthetic loss journal
clock. The first quote precedes the original simulator's first completed
bar. Set warehouse_fixture=True in paper_fixture.provision and use the
normal signed run and pinned recovery calls. For continuous USD 2,500
cases also set warehouse_fixture=True in fxpro_continuous.initialize.
Keep that source binding when advancing the CapitalRef with dataclasses.replace.
A different mode cannot continue that ledger. An isolated USD 100 case
remains possible. The separate USD 100 rejection ledger has no warehouse
mode and cannot be substituted.

## Scope of evidence

The parity test compares terminal status, reason, supervisor review and
every serialized trade field in 10 isolated scenes across three scenarios.
The original and replay streams intentionally have different quote counts,
activity histories and digests. The continuous test separately checks
two adverse-timing stops and the subsequent latch. Equal availability
timestamps and missing minutes are rejected in this fixture. No sorting,
time shifts, interpolation or invented final close are allowed.

A real reader still needs approved development-only custody, qualified
clock, coverage and as-of news evidence, reviewed handling of equal-time
ticks and session gaps, bounded streaming, repeated opportunities and
cross-partition state, and a preregistered evaluation. The generated
results establish no historical performance, profitability or approval.
