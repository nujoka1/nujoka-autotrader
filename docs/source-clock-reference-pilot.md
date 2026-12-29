# H1-D — synthetic day-level reference comparison

Issue #13 freezes three EURUSD UTC pilot days: 2016-12-05, 2024-03-11
and 2024-10-28. The direct 2016-12-05 acquisition attempts were throttled
(HTTP 429); no real comparison is possible from those attempts. Existing
97-month checksum results are not source-clock evidence.

The existing full-month synthetic qualification contract compares supplied
canonical reference CSV, raw QDM CSV and calendar, including integral volume.
This small file-free adapter instead exercises the day-level direct BI5
format via the established bounded hourly decoder, exact integer price units
and QDM timestamp parser. It requires all 24 explicit ordered UTC hour slots
before any row consumption. Missing, empty or malformed hours are unresolved;
the tool cannot infer closure. It compares every timestamp and bid/ask
integer point in sequence under the QDM UTC hypothesis, preserving same-time
multiplicity and exact repeated quotes. No sorting, offsets fitted to data,
tolerance, gap filling or deduplication. BI5 and QDM volume semantics are
not established; volume parity is explicitly false. A two-million-row bound
prevents unbounded comparison. No data files, provider connection or
reference downloads are made by this API or its tests.

Tests use generated rows and LZMA-compressed synthetic BI5 records. Passing
is a format/parity diagnostic, not actual origin, UTC, completeness, calendar,
rights, holdout or research qualification. The synthetic-only label is a
contract, not provenance authentication. An independently acquired and reviewed
reference plus separate authorized file admission, stable raw/reference
custody, recording input hashes, and an exact-day extraction from the approved
development partition remain necessary before any real comparison. Do not
repurpose synthetic results or modify the original receipts. No further
provider requests or rate-limit workarounds are authorized here.
