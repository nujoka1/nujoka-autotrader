# Independent historical acquisition

The legacy hourly EURUSD endpoint uses zero-indexed months and compressed 20-byte records. The current Dukascopy documentation also describes a different daily requester-pays archive; this tool intentionally does not use that archive or AWS credentials. Legacy endpoint availability is unverified until a successful probe. See https://wiki.dukascopy.com/en/development/data-export/ and https://www.dukascopy.com/api/data/get/historical-data-export .

The bounded smoke workflow requests four historical hours on January 15, 2024. It validates compression, quote ordering, timestamp offsets, price scale, positive bid/ask, and complete minute coverage. No fabricated fallback or interpolation. Last observed quote per minute is used with actual timestamp, not the nominal minute close. Hashes record source payloads and normalized CSV. The test period was selected for infrastructure testing, not evidence of an edge.

The existing paper benchmark is limited: hypothetical default constraints can reject all trades, no intraminute stop execution or actual margin specifications, and its overnight filter uses the future exit timestamp. This single-session probe avoids overnight boundaries but does not resolve that flaw for general backtests. Reports are smoke diagnostics, not out-of-sample profitability evidence. Real account authorization is prohibited in this project phase.

Local command: python -m autotrader.history_cli --start 2024-01-15T12:00:00+00:00 --hours 4 --output reports/history-smoke

No Quant Lab paths, data or credentials are used.
