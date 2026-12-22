# AT-D003C — Offline supplemental acquisition inventory

QDM license verification is currently blocked on the operator's host. This
utility enumerates the requested development scope without contacting QDM,
creating directories, changing manifests, or moving interrupted exports.
It shares the existing acquisition lock in read mode and refuses to run when
a cooperating writer owns it, a legacy lock exists, or the lock is absent.
Do not run uncoordinated legacy QDM writers concurrently.

Example from the dedicated code checkout:

    python -B -m autotrader.qdm_context_inventory --project-root "$HOME/Projects/nujoka-autotrader" --symbols GBPUSD USDJPY USDCHF AUDUSD USDCAD --start 2016-12-01 --end 2025-01-01

The date interval is half-open. The default mode checks manifest identity,
bounds, basic validation metadata and CSV size; it does not open or hash CSVs.
A same-size modification can pass metadata-only inspection. Specify
`--verify-content` to re-run structural validation and compare all recorded
validation fields. This can be very slow over hundreds of large CSVs; use a
short interval first.

Statuses distinguish missing months, interrupted acquisition, interrupted
publication, incomplete partitions, invalid/unsafe artifacts, and published
metadata-only or structurally revalidated partitions. The first not-published
month is an inventory hint, not authorization to resume or skip validation.
Exit 1 means at least one requested partition was not classified as published.
An interrupted publication is never promoted by the inventory. No data is
qualified for research; timestamp/calendar completeness remains unresolved.
The inventory is only for the requested scope, not a search for unexpected
partitions outside that scope. Existing data and separate Quant Lab are untouched.
