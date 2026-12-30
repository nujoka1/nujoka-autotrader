# Generated EURUSD intraday scan

Select a new fxpro_continuous account with warehouse_fixture=True, series=True
and scan="regular", "gap" or "silence". Use paper_fixture.run_series with
four distinct empty runtime directories, the original open journal and the
existing test review and pin callbacks. The USD 2,500 fixture exercises sizing
and exits. It says nothing about affordability at USD 100.

Each mode builds one synthetic UTC day with an initial warm-up, four scheduled
template slots and intervening quotes. The two interruption modes change the
third slot and omit the fourth. The Parquet round trip checks all ticks and
completed M1 candles. The last partial minute stays unconfirmed. No external
tick source, data path or broker is accepted.

Each signed scope binds the full generated tape, scenario, prior account and
journal. The cursor counts consumed events, including candle completions, so
equal-time events stay ordered. At each new opportunity the detector consumes
the prefix again without executing it. Execution starts at the first unconsumed
event. The terminal account record pins the next cursor and tape digest.
Rebuilding the prefix costs time and is bounded here to four opportunities.
The runner stops at the last decision. It is not a streaming service.

Day-start equity stays at USD 2,500. Balance, peak, drawdown and consecutive
losses carry across flat intervals. The regular path exercises a target, two
stops and a blocked entry. These outcomes are engineered test cases.

On a long gap with an open position the simulated clock advances past quote
expiry before the returning quote is submitted. Only an observed executable
quote can settle the position. The account then requires review even if the
ordinary exit stress limits pass. With no return quote the tape ends with an
unresolved reservation and a pending account claim. There is no invented
close, automatic retry, cleanup or restart permission.

The storage assumptions of the existing signed series apply. Independent
review is required before merge. No historical validation, profitability
claim, paper release, broker order or trading permission follows.
