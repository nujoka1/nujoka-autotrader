# AT-019B: Offline experiment registry

In experiment mode the incremental scheduler stores five receipts per completed
month in `experiment-registry.sqlite3` beside the JSON reports. A transaction
commits the entire month. Identical registration is idempotent; different or
partial receipts for the same month fail closed. Non-experiment runs do not
create a registry.

Receipts include the frozen configuration and execution costs, definition and
run IDs, scheduler implementation fingerprint, UTC interval, data hashes,
report and result checksums, and summary metrics. The same candidate definition
retains its experiment ID across months; dataset or implementation changes
produce different run IDs. Reports remain the source for individual trades.
All records are development research and carry **no acceptance or capital
accounting claim**.

The scheduler checks receipts on startup and periodic report audits. Do not
edit the database or historical reports in place. SQLite and the scheduler
JSON index are separate stores: if publication is interrupted before the
scheduler records the report checksum, the existing manual-review gate still
applies. A registry row alone is not sufficient to approve that report.
Neither the registry nor the index is a signed ledger.

Use a **fresh report root** for this revision. Do not point it at the running
pilot or register legacy reports under the new fingerprint. After running the
new revision in experiment mode, list the receipts without running a replay:

```bash
python -m autotrader.experiment_registry --output reports/research-v2
```

This prints one JSON object per experiment per month; listing is read-only
and does not itself reverify historical artifacts.
