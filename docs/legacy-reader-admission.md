# AT-R002/I004 — Legacy smoke reader admission

2026-12-21. Follow-up to PR #39; issue #13 remains open.

- `development_boundary.guard_utc_interval` admits explicit UTC half-open development windows. `guard_month_file` requires the actual lexical YYYY/MM parent to match the admitted month and checks aliases and artifact type before reading.
- `history.acquire` and the hourly `history_cli` path reject the entire interval before any network request, including a request crossing the holdout boundary. The low-level acquisition-only `fetch_hour` API is not changed.
- `history_cli --csv` now requires `--month YYYY-MM` and the input under its YYYY/MM directory. `history.import_csv` admits named inputs before reading, normalizes all rows to UTC and rejects rows outside their admitted development interval. Its unnamed direct compatibility API still reads an unlabelled CSV before it can verify row dates; this is not a sealed boundary.
- `screen_cli.main` requires a development, M15-aligned single-month window, a matching YYYY/MM input directory and safe output root/artifact. No changes to its pure byte-input `report` helper or signal/cost calculations. The history CLI also admits its output root before work.
- Eleven new synthetic tests in `tests/test_legacy_reader_admission.py`. Local focused suite: 144 collected, 143 passed, 1 optional PyArrow-dependent skip; existing protected tests unchanged. Required GitHub CI pending.

## Compatibility and remaining limits

Legacy smoke commands intentionally have stricter input admission. Example syntax for a *development-only, already-qualified* CSV is `history_cli --csv <root>/2024/12/quotes.csv --month 2024-12 --output <new-report-root>`; do not move or relabel existing artifacts simply to satisfy the path convention. Do not use the legacy command to inspect restricted data. Pure in-memory helpers accept supplied synthetic values, and generic low-level acquisition/decoding and unnamed compatibility API entrypoints are not independent security boundaries. Copied/mislabelled data, races and mount aliases remain possible absent independent OS custody. The legacy unnamed single replay and alternate diagnostics/walk-forward/ML path/output admission still require review. No actual restricted dataset or report was opened, no network request performed by tests, and acquisition, research services, costs, thresholds, orders and protected tests remain untouched. Source fingerprint changes; don't rewrite historic reports or receipts.

## Scoped migration proposal — 2026-12-25

Owner approved preparation of a separate draft PR; independent review remains required before merge. The unnamed direct CSV compatibility path is removed in this proposal. Dated input and existing month-file guards are mandatory before opening; the regression now requires zero opens for unnamed inputs with or without an explicit month. Existing dated-row rejection and acquisition behavior remain unchanged. Caller enumeration and CI remain pending; lexical admission does not establish provenance or OS isolation. No historical payload access authorized.
