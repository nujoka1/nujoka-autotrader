# Offline corrections

Fixed future exit-date entry filter using a predetermined 23:00 UTC cutoff. Unexpected gaps can cross midnight and are realized at the next observed quote; financing, mark-to-market and gap risk remain unmodeled. This is not an intraday execution guarantee.

Historical requests retry only 429/503, at most three attempts, honor short numeric Retry-After and abort on longer/unknown delay. No rate-limit evasion. CSV alternative: python -m autotrader.history_cli --csv data/quotes.csv --output reports/import-smoke . Header timestamp,bid,ask; ISO offset-aware timestamps; positive paired quotes, ordered contiguous minutes; source hash included. User-supplied provenance is not independently verified. No market data or broker credentials borrowed from Quant Lab.

No live execution. Tests are synthetic. Existing history.md description of future-dependent overnight filter is superseded by this correction.
