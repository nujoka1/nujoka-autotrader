# Synthetic qualification receipt v2 (AT-R004)

This is an opt-in offline diagnostic interface, not a research admission or trading permission gate. The original `qualification_receipt.py` v1 interface and existing tests remain unchanged. New synthetic tooling should prefer v2 where an external digest can be kept independently. No migration or runtime wiring is included.

## Contract

- `issue_synthetic_receipt(raw, reference, calendar, parquet, derived, first, last)` returns canonical JSON bytes and a SHA-256 digest.
- `verify_synthetic_receipt(payload, expected_sha256, raw, reference, calendar, parquet, derived, first, last)` returns None after exact replay or raises; the caller must obtain the expected digest from trusted custody independent of the presented bytes.
- Require a complete development month and five separate explicit YYYY/MM roots. Reject missing, linked, nonregular or aliased artifacts before reading metadata, and require synthetic reference/calendar markers before payload hashing.
- Bind one snapshot of 29 artifacts, including raw/reference manifests and CSV, calendar, warehouse manifest and Parquet, and candle manifest and 21 exact candle streams. Compare both audits against those hashes and repeat the snapshot at the end.
- Bind hashes of the named local implementation source files, Python identity and PyArrow distribution version. These are reproducibility fingerprints, not a signed Git revision, verified loaded code, a full dependency lock or runtime attestation.
- Verify canonical bytes, exact receipt fields, scope flags, date, counts, declared scale and hash coverage before filesystem access. Then check actual implementation and artifact identity and execute both audits again.
- All origin, time/calendar qualification, research admission and trading authority flags remain false. Synthetic labels and matching hashes do not certify market truth. Repeated reads are not a guarantee against concurrent/adversarial mutation or mount/path races. Independent stable snapshot custody and a separately governed holdout boundary remain necessary.

## Evidence

New `tests/test_qualification_receipt_v2.py`: 21 tests, including malformed/forged receipts, cross-store alias and mutation cases, preflight failures, source quarantine, implementation identity, deterministic replay and three real synthetic pipeline cases. Development host: 18 passed, 3 skipped (PyArrow unavailable); required warehouse CI must execute the integration cases. No real market partitions, broker connections, protected tests or costs changed.

No existing legacy runner is admitted by this receipt. Actual source/calendar qualification, independent custody and approved admission of real development data remain separately gated.
