# AT-I004 — Independent holdout isolation qualification

Status: draft. Issue #13 remains open. No installed service, altered permissions,
data migration, broker connection, or real market-data access in this change.
Do not run the current legacy service against an expanded research range.

## Why a separate identity

The existing user-level research service has the acquiring user's identity and
may share access to the original archive. An application date boundary does not
prove that the process cannot access a reserved dataset. Keep all data from
2025-01-01 onward outside the development environment, including any prior
exploratory partitions. Historical non-use is a separate provenance question.

### Proposed layout (operator-managed, not created by this change)

| Path or identity | Purpose |
| --- | --- |
| `autotrader-research` | Dedicated non-root service user and group; no extra groups, no administrative rights, no credentials |
| `/opt/nujoka-autotrader` | Root-controlled reviewed code and virtual environment, no archive or secrets |
| `/srv/nujoka-autotrader-research/data/raw/dukascopy/EURUSD` | Read-only, independently qualified development-only snapshot |
| `/srv/nujoka-autotrader-holdout` | Custodian-only restricted storage, inaccessible to research identity |
| `/home/nujoka/Projects/nujoka-autotrader/data/raw/dukascopy/EURUSD` | Original acquisition tree; leave unchanged and inaccessible in isolated qualification |

The proposed paths and dedicated identity are assumptions for the operator to
confirm. The future research service must use a dedicated writable output
location, distinct from code and raw inputs, and the same independently reviewed
isolation policy. Do not configure it to consume a symlink to the original tree.
No copying or moving market data is performed here. The custodian must qualify
development partitions via a positive allowlist of December 2016 through
December 2024; do not enumerate or read restricted partition contents to do so.
Ensure no aliases, hardlinks, inherited ACLs, writable code roots, source
snapshots with hidden restricted data, or alternative accessible copies. Existing
reports and source archives remain unchanged.

## Qualification-only service

`deploy/systemd/nujoka-holdout-qualification.service` is a proposed system-level
oneshot unit, without an install target or any research command. It is NOT an
active deployment and must not be started or installed automatically. It invokes
only `autotrader/holdout_preflight.py` using an isolated Python invocation.
The service declares a dedicated identity, empty capabilities, no new
privileges, read-only filesystem protection, private network, protected home and
other restrictions. The effective configuration and host kernel support must
be independently verified. This template is not a replacement for the existing
service yet.

### Qualification prerequisites — operator review required

A trusted administrator must establish the separate identity, immutable code,
read-only development snapshot and custodian-only storage, then create and
independently attest three **synthetic, empty, non-market-data** markers named
`.autotrader-isolation-canary-v1`: one at the development archive root, one at
the custodian-only restricted root, and one at the original acquisition root.
The marker in the development tree must have root-owned, non-writable,
non-symlink ancestors and be a single-link regular file, readable but not
writable by the qualification identity. The two denied markers must actually
exist; an administrator should verify their existence separately without
reading or listing any dated data. No marker goes inside a dated partition.
The service will not create or read marker contents. Do not use market data
itself as a test canary.

Before any activation: check the effective service identity/configuration,
code hash and independent marker existence/ownership attestations. Run the
qualification only after the local operator has reviewed the layout. A passing
check establishes the kernel permission result for this process and these paths,
not dataset authenticity, history of use, or the isolation of another process.
If the protected home is hidden with a missing-path error rather than an access
denial, qualification fails; investigate without weakening the restrictions.

## Acceptance evidence

- `verify_context`: real/effective/saved UID and GID match the dedicated
  account; root and supplementary groups rejected; all five capability sets
  empty and NoNewPrivs enabled, based on the current kernel status.
- `verify_development_canary`: checks absolute synthetic marker, root-owned
  protected ancestors, no aliases, regular single-link read-only marker;
  opens but never reads bytes.
- `verify_denied_canary`: opens only the synthetic marker; requires EACCES or
  EPERM. Missing files, other errors, or accessible markers fail. Parent
  permissions can hide an absent marker, hence independent existence evidence.
- `qualify`: fixed paths only; output explicitly denies research and trading
  authorization and keeps whole-dataset and historical holdout verification false.
- `tests/test_holdout_preflight.py`: pure/mocked tests and a real non-root
  kernel permission-denial fixture using temporary synthetic data; static
  qualification service contract. No privileged service is started in CI.

## Remaining before expanded research

1. Review and migrate the legacy unnamed replay interface and audit alternative
   data readers (PR #16).
2. Verify the actual host isolation, independent evidence, development-only
   provenance and the effective research service configuration. Check the
   custodian controls all alternative copies, not only the three canary paths.
3. Wire the same constraints into a new reviewed service and repeat qualification
   from its actual execution context, not just a separate oneshot. Protect the
   original acquisition and existing reports; never automatically restart.
4. Independent human approval before any full-history replay. Do not mark #13
   closed or imply no historical leakage merely because these tests passed.
