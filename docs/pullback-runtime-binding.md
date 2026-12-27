# AT-R009 — mandatory one-shot synthetic runtime binding

This stacked correction responds to the separate Codex review of drafts #75
and #76. It introduces a single intended *synthetic* runtime entry point,
`pullback_runtime.run`, using the persistent deny-only adapter, rather than
the optional standalone pre-fill class. The existing standalone diagnostic
and comparative fixture APIs are not qualified runtime entry points. This
does not alter their historical behavior or route any CLI/service to execution.

Provisioning is explicit and requires an existing empty owner-private 0700
directory. The plan freezes the registered generated scene/scenario, fixed
primary candidate via the specification digest, exact tape and policy
digests, full loss-journal snapshot, absolute path/device/inode of the runtime root,
and the loss-journal's opened directory and held owner-lock identities.
The latter binds the journal's absolute path, directory device/inode and
owner-lock device/inode, validated against the held file descriptor and
named nonlinked private lock. The returned plan SHA256 must be retained externally. Neither
startup nor recovery provisions, repairs or overwrites the plan. One root
supports one execution attempt. The case ID is derived from the plan digest.

Startup checks the externally retained digest, stable root, loss checkpoint
and loss storage identity, then exclusively creates and syncs the attempt directory and
blocked begin receipt before generating/evaluating market events. No arbitrary
market tape or account inputs are accepted; the repository's scripted fixture
generator and fixed account are reused. The persistent pre-fill adapter
performs the independent supervisor challenge and its existing durable
denial receipt; the runtime records an additional terminal summary bound to
that evidence. Early news/loss/risk terminal rejections and fixture end with
no entry get distinct runtime terminal records. No position, reservation,
trade, retry, positive admission or trading is authorized. Unexpected states,
storage faults and incomplete denial evidence leave the claim blocked.

Recovery is read-only, requires the same externally retained digest and
matches the terminal receipt checksum and supervisor denial evidence when
applicable. It never advances or repairs an interrupted claim. No retry is
permitted even when recovery reports a complete rejection. The observed
loss snapshot and storage binding are checked during provisioning, before
claim, after tape generation, before each candidate event and before terminal
publication. Storage identity checks also replay the entire existing journal
record chain and compare it with the held checkpoint; a cached snapshot alone
is not evidence. Corrupted, deleted or unexpected added records, a same-snapshot
journal at another path, substituted directory, or replaced ownership lock are
rejected. Replay failure faults the open journal and no terminal success is
published. Repeated full replay has cost proportional to journal length per
event; this bounded synthetic fixture is not a throughput-qualified live runtime. Version 1 runtime plans without the
storage binding fail closed; no migration or automatic reprovisioning.
Recovery does not open or validate the journal's current storage; recovery classifies
receipt evidence only, not current live account or journal reconciliation.

Limitations: cooperative trusted local filesystem and process, exact code
revision qualification separately required; no independent protection against
same-UID deletion, replacing/refreezing a whole store, filesystem rollback or
malicious rehashing. External plan retention is a caller responsibility and
not a signature or authorization. Generated plan provisioning computes tape
diagnostics but does not execute a candidate. No production service wiring,
real historical data, broker, holdout, positive release or paper trading
authorization. Power-loss durability and actual target-host isolation still
require separate verification. Existing lower-level fixture APIs are not
globally disabled; the new mandatory path is an opt-in *runtime API*, not a
system-wide enforcement boundary against arbitrary Python callers.
