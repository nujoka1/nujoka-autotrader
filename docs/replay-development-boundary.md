# AT-I003 / issue #13 — direct replay admission (partial)

The development interval is [2016-12-01, 2025-01-01). This change adds application
guards, not a cryptographic or filesystem security boundary. It changes no
strategy, price, cost or risk assumptions and consumes no real data.

## Implemented

- `development_boundary.development_range`, `development_month` and
  `parse_month` validate full month-aligned intervals before filesystem reads.
- `research_replay.main` rejects malformed or reserved months before calling the
  runner. `run_many` requires a matching YYYY/MM partition pair or an explicit
  development month, checks lexical paths and disallows symlink aliases before
  opening manifests, then validates each manifest month before hashing price data.
- `capital_replay.run_month` validates a complete development month and applies
  the partition and manifest guards before price access.
- `ml_baseline.load` checks the entire requested half-open interval before any
  partition access, then applies per-partition and manifest checks.
- New synthetic tests (no protected existing test edits) cover invalid/restricted
  dates, boundary crossing, mismatch, nested partitions, aliases and early read
  rejection. Existing scheduler, experiments and walk-forward paths already pass
  matching date-labelled partitions.

## Remaining critical gaps

- The legacy `research_replay.run` convenience API retains the existing unnamed
  fixture interface to preserve the protected integration test; without an
  explicit date it can read one unbound manifest before checking its date.
  New callers must supply `first` or matching date-labelled directories.
  A separate reviewed migration is needed to remove the legacy branch and
  update its protected fixture callers. Do not describe this as a complete seal.
- Generic low-level data readers, arbitrary caller-supplied aliases/copies,
  mislabelled inputs, concurrent replacement races and all alternate historical
  readers are not exhaustively secured by these checks.
- Enforce separation at the OS/filesystem layer: use a research identity with no
  permission to access restricted data and separately managed holdout storage.
  Verify it independently before the expanded historical research. Application
  guards alone cannot establish that no restricted data ever influenced choices.

No broker access or service changes. No existing research reports modified.
Issue #13 remains open until all remaining paths and independent isolation are
reviewed and verified.

## Reviewed migration proposal — 2026-12-25

Owner approved preparation of an isolated draft PR, not merging. Both disk replay entrypoints now require matching lexical YYYY/MM development partitions even with explicit first. The legacy manifest-first branch is removed. Synthetic pipeline paths are dated; numerical and tamper assertions remain unchanged. The legacy one-read regression expectation is replaced with zero-read rejection and mixed/unnamed explicit-month cases. CI and independent review pending; caller enumeration remains partial. Host isolation H1–H5 and issue #13 remain open. No historical payloads or broker access.
