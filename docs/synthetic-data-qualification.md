# AT-R004 — source-clock, calendar and tick qualification contract

Base: PR #46, 13950021a21671cda61596b990d32dd511f34931.
Scope: read-only synthetic EURUSD fixture audit, not a real data release.

## Existing gap and decision

QDM `qdm_bulk.py::validate` certifies CSV structure, chronological bounds and
basic decimals, not timezone or full coverage; manifest flags remain
timezone=unconfirmed and calendar_reconciled=false. `warehouse.py::convert`
attaches UTC based on explicit operator confirmation, not independently
authenticated per-month evidence. `calendar_audit.py::audit_month,classify`
compares CSV/Parquet and reports missing minutes with conservative Saturday
diagnostics; it does not prove source completeness, calendar reconciliation or
research acceptance. Neither a nonempty partition nor the absence of missing
minutes is proof of tick-level completeness.

## New opt-in synthetic audit

`data_qualification.py::qualify_synthetic_month` requires three explicit
separate YYYY/MM development partition roots: raw QDM (manifest.json and
ticks.csv); synthetic same-provider reference (manifest.json and ticks-utc.csv);
synthetic calendar (calendar.json). The fixture-only reference and calendar
schema/provider (test-dukascopy) are deliberately not actual source credentials.
The API has no CLI, no network acquisition, no trading runtime integration and
no automatic quarantine/move/write. It checks all lexical paths for date/bounds,
non-alias/single-link files, separate roots and metadata month before accessing
tick payloads. Metadata JSON duplicate keys and unexpected schemas are rejected.

Reference manifest: schema synthetic_utc_reference_v1, provider test-dukascopy,
start/end_inclusive, timezone UTC, price_scale 100000, rows, sha256. Reference
CSV: timestamp_utc,bid_points,ask_points,source_volume; canonical explicit UTC
millisecond Z label, ordered int64 quotes and nonnegative integer volume.
`_rows,_scaled_decimal,_reference_int` parse QDM timestamps as a UTC hypothesis,
enforce millisecond precision and bounds, exact decimal-to-point and integral
volume conversion without ambient Decimal rounding, and chronology/spread
constraints. Row-by-row ordered comparison with explicit UTC reference detects
offset shifts, missing/substituted quotes and count mismatches even within a
covered minute. Independently recomputes QDM structural summary, including count,
first/last, same-timestamp rows, max-gap ms, dates, actual bytes and raw SHA-256.
Distinct quotes sharing timestamps are retained. Repeated exact rows at the same
timestamp, including nonadjacent duplicates, require review; no deduplication.
All input hashes are computed before/after, and the parsed metadata hashes
are checked against the same byte fingerprints. Not a defense against a
privileged writer changing and restoring bytes during the audit.

Calendar JSON: schema synthetic_market_calendar_v1, provider test-dukascopy,
start/end_inclusive, local_zone (IANA), windows ordered contiguous and covering
exact entire UTC month. Each window provides start_utc/end_utc aligned to whole
minutes, local_start/local_end ISO with correct offset, state open/closed and
reason session/weekend/holiday/rollover/maintenance/other_documented_closure.
`_calendar_minutes` verifies UTC-to-local endpoint mappings with zoneinfo,
including spring-forward nonexistent labels and fall-back repeated hours. No
weekend/holiday convention inferred; supplied source windows define expected
open minutes. An expected open minute without ticks or observed closed minute
is a quarantine-review flag with exact UTC epoch-minute ranges, not a file move
or proof all markets must emit each minute. Source identity, real provider
calendar, clock correctness and installed tzdb version are not independently
authenticated by the tool.

Diagnostic statuses: synthetic_consistent, quarantine_review_required, or
exception on malformed/mismatched evidence. All results explicitly keep
independent_source_authenticated, timezone_qualified, source_count_independently_verified,
calendar_reconciled, warehouse_row_parity_verified, research_accepted and
trading_authorized false. Matching invented files, matching row counts or
locally supplied hashes do not establish independent custody or qualification.

## Validation

Python 3.12.16, focused isolated mirror:
`PYTHONDONTWRITEBYTECODE=1 python -B -m unittest discover -s tests -p 'test_*.py' -q`.
285 collected, 284 passed, 1 optional PyArrow skip. 28 new synthetic tests.
Existing protected tests and implementation files unchanged. Base PR #46
O/W successful (50840953262, 50840953288).

Exact tests in tests/test_data_qualification.py::DataQualificationTests:
- test_consistent_synthetic_result_is_not_real_qualification
- test_shifted_timestamp_rejected_even_with_equal_counts_prices
- test_changed_bid_ask_or_volume_rejected
- test_missing_reference_row_detected_despite_same_minute_coverage
- test_extra_reference_row_detected
- test_equal_timestamp_distinct_quotes_preserved_in_order
- test_exact_duplicate_nonadjacent_same_timestamp_flagged_not_removed
- test_missing_open_minutes_and_closed_ticks_report_exact_intervals
- test_spring_forward_boundary_requires_correct_local_offset
- test_fall_back_repeated_local_hour_uses_distinct_offsets
- test_calendar_gap_overlap_and_incomplete_month_rejected
- test_no_inferred_saturday_or_rollover_exemption
- test_manifest_interval_mismatch_rejected_before_tick_hash
- test_raw_manifest_embedded_out_of_month_timestamp_denied_before_access
- test_restricted_or_mislabeled_path_denied_before_metadata
- test_alias_hardlink_and_root_overlap_denied_before_metadata
- test_reference_timezone_and_scale_metadata_not_assumed
- test_reference_naive_timestamp_or_noncanonical_integer_rejected
- test_structural_summary_must_match_independently_parsed_stream
- test_reference_declared_row_count_checked_against_stream
- test_structural_gap_milliseconds_recomputed_exactly
- test_manifest_and_tick_byte_changes_are_detected
- test_metadata_changed_after_parse_before_fingerprint_rejected
- test_final_rehash_detects_mutation_during_row_comparison
- test_exact_decimal_scale_independent_of_low_precision
- test_fractional_volume_and_overprecision_quote_fail_closed
- test_numeric_overflow_or_unbounded_exponent_rejected
- test_leap_month_last_millisecond_inclusive_and_end_exclusive

## Remaining gates

No actual archive was read and no real partition qualified. Source origin,
independently acquired exact same-provider reference, actual holiday/session/
rollover schedule, real clock anchors and timezone database provenance require
trustworthy evidence and independent control (issue #13, calendar issue #14).
The one-tick-per-open-minute expectation and strict exact duplicate review are
synthetic conservative diagnostics, not a calibrated provider microstructure
or universal forex rule. Same-provider ordered quote/reference proof is not
an apples-to-apples exact comparison with a different broker feed. This audit
does not inspect macro-event release times, news availability, parquet or
candles, or perform data-source acquisition. Real ingestion and reports remain
unchanged; notably the old warehouse integer-price conversion still uses
ambient Decimal multiplication and needs exact typed units and parity tests.
Next: shared exact typed price units and warehouse-to-candle reconciliation
using synthetic fixtures; real use remains blocked by independent custody.
