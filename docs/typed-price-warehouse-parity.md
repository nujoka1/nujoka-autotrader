# AT-R004 — exact EURUSD price units and transformation parity

Status: synthetic implementation only; real-source qualification, calendar completeness,
independent holdout custody and permission to research remain separate gates.

## Storage contract

- Raw quote text converts exactly to integer points (100,000 points per quoted EURUSD
  unit; 10 points per pip). Integer conversion does not depend on Decimal context.
- Parquet stores UTC millisecond timestamps and int64 bid, ask and source volume.
  A quote must be positive, non-crossed and representable at twice its point value.
- Candle prices are doubled points (200,000 per quoted unit; 20 per pip): bid = 2*bid,
  ask = 2*ask, mid = bid+ask. An odd midpoint is exact, not rounded. All 21 existing
  period/side files and their headers retain their format. Equal timestamps retain
  source order and missing minutes are not fabricated.
- PointPrice, DoubledPointPrice and their delta counterparts are static NewType
  names; the existing int ABI is retained and runtime type/range checks sit at
  conversion/aggregation boundaries. This is not global dimensional type enforcement.
  Tick execution remains in single points; candles remain doubled points. Capital
  replay, cost rules and risk thresholds are unchanged.
- Strict parsing rejects fractional points/volume, nonfinite values, malformed
  tokens, and sub-millisecond timestamps instead of silently coercing them.
  This stricter ingestion may reject old inputs that were previously accepted.

## Evidence and limitations

`warehouse_parity.audit_month(raw, parquet, derived, first, last)` is a read-only,
explicit development YYYY/MM API, not an acquisition hook or CLI. It checks manifest
intervals, source linkage, schema and counts; hashes all input artifacts before and
after; compares every raw CSV and Parquet row (timestamp, both sides and volume);
recomputes structural metadata and compares every candle row against direct tick
aggregation. Rewriting hashes alone cannot hide a transformation discrepancy.
Ordinary reuse checks schema/count and recorded hashes, not full row parity.
Run only against authorized stable snapshots; before/after hashes are not a lock
against a concurrent adversarial file replacement, and the API is not OS custody.

`test_price_units.py` pins context-independent arithmetic, odd midpoints, pip
conversions, existing fill-unit semantics, timestamp boundaries, missing bars,
direct/fast aggregation against an independent seeded grouping oracle, and
all 21 candle stream comparisons. `test_warehouse_parity.py` pins fail-closed
manifest/admission checks and actual synthetic publication/reuse, wrong schema,
and row corruption with rewritten hashes. PyArrow integration is mandatory when
REQUIRE_WAREHOUSE=1; local skips are not passes. No real partition was tested.
This work does not establish source clock, calendar or dataset completeness,
authorize research, or enable trading. Existing report/artifact provenance must
remain bound to its original source revision; revalidation is required before
claiming equivalence under the changed parsing and transformation code.
Performance on full history is unmeasured.
