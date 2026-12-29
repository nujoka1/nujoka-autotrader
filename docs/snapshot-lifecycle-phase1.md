# AT-R002 Phase 1 synthetic lifecycle foundation

The model in `autotrader/snapshot_lifecycle.py` performs no IO. It creates
immutable records along PLANNED → STAGING → VERIFYING → VERIFIED → PUBLISHED.
Any illegal transition, missing evidence or malformed evidence returns BLOCKED.
BLOCKED and PUBLISHED cannot advance along the lifecycle. Explicit blocking is
always permitted. Callers must retain the returned value.

VERIFIED requires an exact evidence schema with literal true checks for synthetic
scope, complete inventory, permissions, storage and development admission.
Inventory must be nonempty, ordered and unique by canonical development month.
Each month binds expected, staged and before/after source SHA256 values, all
identical, plus equal nonnegative integer byte counts. This models one aggregate
artifact per month. PUBLISHED requires fresh validation of identical evidence.
Canonical JSON stored in the record prevents mutation through caller containers.

These are caller-supplied synthetic assertions. Completeness is asserted against
the caller's fixture inventory, with no independently frozen plan yet. Checksums
are compared, not computed from files. Permissions and storage are asserted,
not probed. No provenance, research, trading, filesystem publication, crash
durability or immutable custody claim is made. Reports explicitly deny each.
Direct record construction and retaining an earlier immutable record are possible.
This module is a logical contract, with no adversarial persistence boundary.

Recovery classifies PLANNED with both artifacts absent as UNSTARTED. Every other
state or unknown observation is BLOCKED_REVIEW, including claimed PUBLISHED.
It performs no resume, promotion, cleanup or filesystem reconciliation.

Before implementation, processing_lock, approved_trial publication/locking,
warehouse staging, trial_registry, development_boundary and research_admission
were inspected alongside processing and atomic synthetic approval recovery docs.
The model reuses development month admission. Filesystem locks and publication
helpers are deliberately left for subsequent phases because invoking them would
create physical guarantees outside this phase's contract.

Subsequent phases require a frozen inventory plan, authenticated evidence binding,
actual byte/permission/storage checks, exclusive writer coordination, durable
state storage, no-overwrite atomic publication, interruption tests, recovery
reconciliation and independent custody verification. No existing reader consumes
this model and no historical work is authorized by its results.
