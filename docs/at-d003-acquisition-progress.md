# AT-D003E — Opt-in persistent acquisition progress receipts

Once QDM itself can verify its license, run the existing supplemental CLI
with the additional flag `--journal-progress`. This creates a unique SQLite
database below data/context/progress under the existing acquisition lock.
The printed progress_journal path identifies that run. No previous journal
is overwritten. Existing invocations without the flag are unchanged.

The journal records run and registry boundaries, selected symbol/month,
update/export starts and completions, UTC re-verification where required,
structural validation, publication, reuse, partition completion and terminal
run failure/success. Each record commits separately with SQLite synchronous
FULL. Failure details contain only exception class names, not raw license
payloads. Per-attempt retry diagnostics remain in QDM logs or terminal output.
A journal write failure stops the acquisition; failure writing after an actual
QDM operation or publication can leave evidence incomplete. A subsequent
inventory or explicit validation is still required.

Inspect a completed or stopped run without QDM:

    python -B -m autotrader.qdm_progress /path/to/acquisition-<id>.sqlite

The read-only inspection reports the planned scope, ordered observations and
terminal status. A missing terminal receipt is incomplete_or_running, not
success. A hot SQLite rollback journal after a crash may require offline
recovery by the operator; inspection does not perform repairs. This is
diagnostic evidence, not an authenticated, tamper-proof journal, and wall-clock
times are not independent provider timestamps. A full power-loss durability
test remains open.

A completed update receipt never authorizes skipping a future update, which
would require independent verification of the provider cache. Likewise, a
completed export receipt is not evidence of structural validation without
the matching manifest and CSV. No strategy admission, broker authorization,
calendar qualification, main EURUSD data modification or Quant Lab changes.
