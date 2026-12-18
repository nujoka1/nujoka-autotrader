# AT-FI-007 — FRED/ALFRED acquisition pilot

This is an offline data qualification adapter, not a trading signal or a
qualified point-in-time feature warehouse. It implements one series only:
CPIAUCSL. The existing tick warehouse is neither read nor modified.

Official API: https://fred.stlouisfed.org/docs/api/fred/series_observations.html
Output type 1 records real-time validity intervals at date precision. The
interval start is not an independently verified publication time and may be
clipped by the requested real-time window. Do not infer midnight availability.

## Run from the repository root on native Ubuntu

Use a locally configured FRED_API_KEY, never paste the value into a terminal
transcript or commit it. The first authenticated smoke test is intentionally
small; it writes only a staging artifact (the data directory is gitignored).

    python -m unittest discover -s tests -p 'test_macro_acquisition.py' -v
    python -m autotrader.macro_acquisition --start 2017-01-01 --end 2017-03-31 --output data/macro_staging/CPIAUCSL-pilot.json

If the smoke test succeeds, inspect the manifest and qualify source metadata,
licensing and vintage coverage. Do not run the full acquisition until these
checks are reviewed. A future full-development request can use the defaults
(2016-12-01 through 2024-12-31 inclusive). No 2025+ queries are accepted.

The artifact is a self-contained JSON bundle containing normalized observations,
a deterministic SHA-256 of the canonical observation array, query parameters
without credentials, acquisition UTC, record counts, missingness, and explicit
unqualified flags. It is published exclusively and atomically on a local
filesystem. Failed downloads leave no final artifact; interrupted transfers
must restart, not resume from an unverified offset.

Hard limits: 1,000 rows/page, 100,000 rows total, 8 MiB per response, three
attempts/request, 30-second socket timeout, no redirects. The adapter rejects
invalid dates, restricted dates, missing or inconsistent pagination, overlapping
vintage intervals, nonfinite values, empty results and all-missing results.

Outstanding: actual authenticated provider smoke test, series metadata and
rights, independent timestamp and vintage completeness checks, persistent
resumption, generalization to all registered series, point-in-time warehouse
and tests of availability-time joins. No research acceptance or trading
authorization is implied. Never use this staging data for live decisions.
