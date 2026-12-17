# Historical numerical parity checkpoint

Source: FxPro cTrader connector, EURUSD M15, 2026-12-15 00:00 to 12:00 UTC, half-open interval. 49 returned candles, 48 retained after excluding the ending boundary. Canonical row JSON SHA256 (sorted keys, compact separators): f28d5c9d64cef75e412a847f2c143a6089c2c4b1ca86bd0b2f2159c5d0946211.

Executed a local Python reproduction of volatility_screen.screen from commit 25cc754, with extracted candle validation and Bar dependencies. This is not a clean-checkout integration run. Historical rows transcribed from connector output. All 12 experiment combinations matched independent JavaScript reference values for round trips, gross points, net points and drawdown points (48/48 numerical fields).

| Strategy | Round trips | Gross points | Net at 10 points cost | Drawdown at 10 points cost |
|---|---:|---:|---:|---:|
| Trend | 3 | -50 | -80 | 81 |
| Breakout | 1 | -99 | -109 | 113 |
| Reversion | 1 | 99 | 89 | 14 |

Costs 0, 10, 20, 30 points; ten points equal one pip. No raw data committed. No profitability or deployment claim. Next gate: full clean-checkout CLI integration with locally authorized broker exports, broader chronological testing, and measured execution costs. Quant Lab and observer untouched.
