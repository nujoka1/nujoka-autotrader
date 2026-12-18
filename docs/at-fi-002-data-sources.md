# AT-FI-002 — Financial intelligence source registry
Status: proposed registry; no provider qualified by this document alone. No downloads or credentials committed.

| Source | Dataset | Priority | Required qualification |
|---|---|---|---|
| https://fred.stlouisfed.org/docs/api/fred/ | FRED/ALFRED observations and vintages | P0 | API smoke test, series metadata, vintage completeness, per-series rights |
| https://www.bls.gov/schedule/ | US release calendar | P0 | Historical actual publication timestamps, timezone and rescheduling |
| https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm | FOMC events | P0 | Historical release times and revisions |
| https://www.ecb.europa.eu/ | ECB decisions and rates | P0 | Historical timestamps, rights |
| https://ec.europa.eu/eurostat/ | Euro area releases | P0 | Historical timestamps, rights |
| https://help.ctrader.com/open-api/ | Broker metadata and read-only observations | P0 | Demo account, scope, units, margin, cost and rate limits |
| Existing Dukascopy/QDM warehouse | EURUSD ticks | P0 | Existing provenance, calendar and integrity checks |
| Existing observer | Broker quote and execution observations | P0 | Timestamp, account scope, actual versus simulated fills |
| https://www.cftc.gov/MarketReports/CommitmentsofTraders/ | Positioning | P1 | Publication lag, contract mapping, rights |
| Dukascopy/QDM | GBPUSD, USDJPY, XAUUSD pilot | P1 | Symbol coverage, units, costs, storage, rights |

Initial FRED candidates: CPIAUCSL, CPILFESL, PAYEMS, UNRATE, GDP, PCEPI, PCEPILFE, FEDFUNDS, DFF, DGS2, DGS10, T10Y2Y, VIXCLS, DTWEXBGS, DEXUSEU, ICSA, ECBDFR, DCOILWTICO. IDs and availability require metadata verification. No claim of historical intraday availability.

Required manifest: source ID, dataset ID, schema version, acquisition UTC, observation date, release timestamp if verified, availability timestamp if verified, vintage/revision, timezone provenance, checksum, row count, coverage, missingness, licensing status, partition classification. Unknown timestamps remain unknown; do not infer midnight or use observation date as release time. Date-only vintages are not eligible for intraday event decisions without independently verified availability.

Development availability boundary: before 2025-01-01 UTC; intended holdout and quarantine follow AT-FI-001. Keep restricted data outside research-accessible roots. No forward filling before publication. Missing or stale critical calendar state blocks new entries, not protective exits.

Acquisition acceptance: bounded retry and pagination, secret redaction, atomic publication, deterministic manifests, duplicate checks, schema validation, offline fixture tests, one-series authenticated smoke test, independent timestamp verification. FRED_API_KEY local environment only. No external provider has been qualified yet.
