# AT-R002 — Explicit month binding for direct transformation readers

Issue #13 remains open. This increment is stacked on the reviewed-scope draft
PR #70 so its replay fixture migration is retained, rather than duplicated or
overwritten. Independent human review of both PRs remains required.

## Scope and behavior

The prior guard_paths admits a complete development month and rejects aliases,
but an unnamed leaf may still pass. At warehouse.convert, candle_store.build
and calendar_audit.audit_month, this allows manifest reads before each input
or output path is positively bound to the declared development month.

These three entry points now call require_named_partitions before existing
metadata guards, optional PyArrow imports, manifest or payload access, or
publication. Both paths must have the exact canonical YYYY/MM suffix matching
the explicit complete development month. Mixed unnamed/named, malformed,
nested, mismatched and restricted labels fail closed. Missing correctly named
outputs remain permitted. The existing UTC confirmation and all existing
alias, manifest, hash, numeric and tamper checks remain in place.

The CLI loops and process_history construct dated partitions and need no API
migration. A static scan of the 136 tracked Python source modules and 128
test modules at the PR #70 head identified the affected direct call sites
and fixtures. This is not proof against dynamic dispatch or alternate readers.

## Protected-test migration

- test_warehouse.py: date the raw and output roundtrip fixture paths only;
  keep all conversion, reuse, value and corruption assertions.
- test_pipeline_integration.py: date the raw fixture; PR #70 already dated
  warehouse and candle fixtures. All numeric, replay, scheduler, ledger and
  tamper assertions remain unchanged.
- test_partition_reader_admission.py: date otherwise-valid peers and alias,
  hardlink, nonregular, per-artifact and reuse fixtures so their intended
  rejection mechanisms remain reachable. Keep existing error assertions
  and the two-read, zero-hash reuse regression. Add two adversarial tests
  covering unnamed and mixed paths before metadata/IO and malformed paths.

No other existing tests are modified. No real data, broker, host permissions,
historical reports, acquisition behavior or trading authorization is changed.

## Limits

This is application-level lexical and metadata admission only. Copied or
mislabelled data, TOCTOU, mount aliases and independent provenance still
require OS isolation and custody evidence. Low-level helpers and acquisition
paths remain distinct capability boundaries. Changes to source fingerprints
require review; prior reports or receipts must not be silently requalified.
No merge or research authorization follows from test success.
