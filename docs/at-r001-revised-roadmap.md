# AT-R001 — Revised engineering roadmap (proposal)
Date: 2026-12-18. Status: proposed; not release authorization.
Scope: AutoTrader only. Existing docs/scope.md and docs/system-acceptance.md remain authoritative until independently approved changes. No live orders, broker access, credential changes, or Quant Lab integration. Do not change or restart the running acquisition/research checkout. New research revisions require separate output roots.

## Evidence baseline
Remote source review, not local runtime certification.
- docs/scope.md: simulation only; independent risk; realistic costs required.
- docs/system-acceptance.md: synthetic warehouse acceptance protocol; real data and execution qualification remain blockers.
- .github/workflows/ci.yml: offline unittest and compileall jobs; branch enforcement and actual CI results not verified.
- autotrader/experiment_registry.py::_records, register: post-run transactional receipts bind candidate configuration, implementation digest, raw/tick/candle hashes and results; development dates before 2025 enforced here. Not a pre-run trial registry; no global count of attempted/failed sweeps or signed gate hash.
- autotrader/incremental_scheduler.py::fingerprint, Scheduler.__init__, cycle: hashes all package Python files, rejects changed configuration in existing output root, audits receipts and artifact metadata. Calls worker with utc_confirmed=True; this is not independent timezone evidence. Existing outputs remain exploratory.
- Earlier partial source review identified synthetic shadow freshness, blocking tick iteration, simulated stops and fresh-ledger-only startup; exact test coverage and current revision parity remain unverified.
- Local acquisition last reported 69/120 monthly manifests; current count, actual coverage and local reports unverified.

## Requirement reconciliation
Status P = partial evidence, U = unverified, N = missing in previously inspected path (not repository-wide absence). No item is certified closed.
| Source ticket | Status | Next acceptance evidence |
|---|---|---|
| T-001 | P | Independent restricted identity, protected paths and enforced branch rules; negative permission test |
| T-002 | U | Owner-ratified signed gates, report binding and tamper rejection |
| T-003 | P | Pre-run receipts including failures and all attempted configurations; independent trial count |
| T-004 | U | Human-controlled release signing; keep live mode absent until authorized |
| T-005 | P | Source timezone evidence and independent calendar reconciliation |
| T-006 | P | Quarantine enforcement and injected defects |
| T-007 | P | Audit both projects for contamination; independently isolate holdout |
| T-008 | U | Typed price units and conversion property tests |
| T-009 | P | Source-tagged cost model; swaps and execution friction stress |
| T-010 | U | Separately authorized demo-only calibration; no broker calls in this ticket |
| T-011 | P | Cost-aware sizing, broker volume and margin constraints; never round up |
| T-012 | P | Qualified development-period annual and regime reports |
| T-013 | U | Preregistered purged evaluation, dependence-aware uncertainty and multiplicity control |
| T-014 | P | Engine reruns under individual and combined stresses |
| T-015 | P | Point-in-time regime/session/news attribution |
| T-016 | U | Hashed candidate hypotheses before runs |
| T-017 | N | Offline ML must demonstrate incremental executable economic value before integration |
| T-018 | U | Sealed evaluation; inconclusive is not pass |
| T-019 | U | Same policy across five hypothetical account sizes |
| T-020 | N | Independent process responds to blocked feed; supervisor death blocks entries |
| T-021 | N | Separate clock, quote receipt and account snapshot timestamps |
| T-022 | N | Track filled exposure immediately; unprotected exposure emergency state |
| T-023 | U | Idempotency and unknown-state reconciliation fault tests |
| T-024 | N | Restart adoption only after reconciliation and verified protection |
| T-025 | P | Fault suite with conditional scenario losses, not guaranteed maximum loss |
| T-026 | P | Commit/config/data/model/gate hashes and replay parity |
| T-027 | P | Persistent stand-down and independently tested drift monitoring |
| T-028 | U | Sustained shadow evidence with predefined criteria |
| T-029 | U | Fail-closed eligibility checker; no automatic promotion |
| T-030 | U | Separate pre-canary controls from post-canary calibration; no live authorization |

## Corrections to colleague specification
- US payroll example: 08:30 Eastern is 12:30 UTC in daylight time and 13:30 UTC in standard time. Price spikes are corroboration, not timezone proof.
- All proposed numeric gates remain unsigned; no threshold is ratified by this document.
- A filled position is exposure even before stop confirmation. Unknown broker state must be reconciled before retries or emergency actions.
- Stop loss and scenario stress are not absolute loss guarantees.
- Minimum sample counts alone do not establish statistical power; use dependence-aware uncertainty.
- CODEOWNERS and hashes do not enforce independent authority without external branch/identity controls. Agents may propose new tests in isolated branches but cannot approve or weaken protected acceptance criteria.
- Holdout acquisition is distinct from research access; never use prospective holdout data for development or calendar profiles.
- Preserve 1:1 leverage and existing risk defaults pending independent review; no account-specific relaxation.
- No deadline authorizes real-money deployment.

## Dependency-ordered backlog
| ID | Scope | Depends on | Acceptance / failure |
|---|---|---|---|
| AT-R002 | Governance and holdout inventory | R001 review | Identify actual branch rules, identities, research readers and contamination; unresolved evidence blocks qualification |
| AT-R003 | Pre-run trial registry and signed protocol design | R002 | Every attempt registered before execution; missing receipt or unsigned qualification protocol rejected |
| AT-R004 | Data qualification and typed units | R002 | Evidence-backed timezone, calendar, quarantine and conversion tests; no unqualified acceptance |
| AT-R005 | Independent supervisor and freshness | R002 | Synthetic blocked iterator and supervisor-death tests; no broker calls |
| AT-R006 | Cost and sizing model | R003,R004 | Explicit assumptions, exact stress reruns, property tests; no rounding up |
| AT-R007 | Research harness and preregistration | R003,R004,R006 | Null/planted-edge validation, purged splits, trial accounting, uncertainty; no holdout access |
| AT-R008 | Baseline and strategy research | R007 | Annual/regime metrics, outlier removal, parameter sensitivity, trend/reversion/breakout controls |
| AT-R009 | Lifecycle and restart safety | R005 | Mock fault tests, unknown-state halt, unprotected exposure tracked, no duplicate orders |
| AT-R010 | Provenance and stand-down | R003,R005,R009 | Replay parity, persistent halt, tamper tests |
| AT-R011 | Calendar intelligence and optional ML | R008 | Development-only monthly profiles; executable labels; incremental benefit over baseline |
| AT-R012 | Authorized demo calibration and account viability | R006,R009,R010 | Separate human authorization, measured fills, no live funds |
| AT-R013 | Independent holdout and shadow qualification | R008,R010,R012 | Sealed candidate set, independent evaluation, adequate evidence; inconclusive blocks release |
| AT-R014 | Release eligibility and canary protocol | R013 | All mandatory blockers independently closed, human authorization; no automatic promotion |

R002 is the next ticket. R005 design and synthetic work may proceed in isolation after governance review. R004 can qualify completed partitions without touching acquisition staging; full-history acceptance waits for complete qualified data. No existing service restart or source checkout update while acquisition runs. Do not reuse old scheduler output roots after source changes.

## Acceptance of this document
Review scope, ticket mapping, dependencies and unresolved evidence. Documentation only; no runtime or protected tests changed. No gate closed by this commit. All DB-1 through DB-15 remain open or unverified until independently evidenced.
