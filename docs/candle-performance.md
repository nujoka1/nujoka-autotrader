# AT-018D exact hierarchical candle aggregation

The previous reference derive function is preserved. Production build now computes all three M1 quote series once per tick, then rolls exact minute OHLC and counts into the six larger timeframes. Bid/ask/mid extrema are independent, midpoint calculated at tick level, equal timestamps retain input order, UTC boundaries and missing minutes unchanged. No floating point prices, no synthetic gaps, no changes to QDM acquisition or existing published partitions.

Randomized parity tests compare every per-series row and coverage against reference implementation. Expected lower CPU work; actual speedup unknown. Real validation: build December 2016 into a separate root, compare output digests with existing partition. Never overwrite baseline.

python -m autotrader.candle_store --dest data/candles-fast-check/EURUSD --start 2016-12-01 --end 2017-01-01

Compare manifests' outputs, ticks, coverage, price scale, interval and source digest exactly. Default offline CI previously passed shared-pass experiments; hosted warehouse workflow still failed, local PyArrow tests previously passed. Calendar completeness and trading acceptance remain unverified.
