# AT-R002 Phase 4 — Synthetic atomic no-overwrite publication

Publication accepts only the exact successful VERIFIED record retained by its
original live SyntheticWorkspace handle. It reuses the persistent writer lock,
requires the original directory identity, and rejects an existing destination,
additional entries or any earlier publication attempt. No external workspace
path, historical data path or arbitrary payload is supported.

Before renaming, it reads back the canonical plan and every known deterministic
fixture again, checks bytes, size, hash, ownership, mode, single-link type and
identity, and revalidates the logical plan/evidence binding. A canonical
publication-prepared.json receipt binds the plan and evidence and explicitly
denies research and trading authorization. The receipt is written exclusively
and fsynced, re-read, then the staging directory is fsynced. Namespace and
artifact metadata are rechecked before the rename.

Linux libc renameat2 with RENAME_NOREPLACE atomically moves the stage directory
to published, relative to the original root descriptor. No fallback to
check-then-rename or overwrite is permitted. Unsupported kernel, libc or
filesystem behavior fails closed. A racing empty destination must not be
replaced. The parent directory is fsynced after rename, then identity and
inventory are checked again. The logical PUBLISHED result is returned only
after all these steps succeed. Tests verify barrier order and actual
no-overwrite behavior, including a destination introduced at rename time.

The receipt is intentionally PREPARED, not a durable completion marker.
A failure before rename retains staging; a failure after rename can leave a
visible published directory without a successful return. Either case requires
review, with no automatic retry, cleanup, deletion, adoption or promotion.
The in-memory attempt flag and exact-record requirement apply only to a live
handle. The existing model's reports still deny physical publication
qualification, crash durability, custody, provenance and authorization.

The test harness trusts Linux /tmp and cooperating writers. This is not
protection against same-UID or privileged adversaries, mount changes or
hostile filesystems. Actual power-loss persistence, durable journaling,
restart reconciliation, independent custody and host qualification remain
unverified. Phase 5 must exercise process interruption and conservative
reconciliation. No historical data or broker access is authorized.
