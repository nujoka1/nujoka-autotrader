# AT-P001 — Delegated trading: account mandate and threat model

Status: **synthetic contract and proposed architecture only**. No account
connection, credentials, real consent, platform integration, order dispatch,
candidate admission, production deployment or legal clearance. This ticket
does not advance any of the R-series release gates. Target: MT5 first; MT4
is an independent compatibility and security qualification. cTrader remains
a separate possible adapter. This is not a general-purpose remote trading
service or a custody service.

## 1. Source baseline and trust boundaries

Reviewed parent source: `eb7d7f07c832615bd3de5cc531e3a3bc596ec214`
(AT-M010, draft PR #61). Existing documentation and implementation:

| Current component | Evidence at parent | Boundary / outstanding limitation |
|---|---|---|
| Offline scope and independent release | docs/scope.md; docs/system-acceptance.md | Simulation only; no AI-generated orders, live broker endpoints or self-modifying risk limits |
| Risk | autotrader/risk_admission.py::assess_research_decision, ::admit_fixture; docs/risk-gate.md | Research-only, caller assertions; gate must remain independent from strategy/model |
| Independent heartbeat | autotrader/supervisor_channel.py::SupervisorChannel.check; docs/AT-R005-supervisor-challenge.md | Cooperative synthetic liveness, not account/host authentication or dispatch interlock |
| Ledger | autotrader/execution_ledger.py::Ledger.reserve, ::transition; docs/execution-ledger.md | Offline reservations, not authenticated broker IDs or proof of fills |
| Reconciliation | autotrader/broker_reconcile.py::compare, ::reconcile; docs/broker-reconciliation.md | Dedicated flat demo comparison, not verified live ownership or permissions |
| Chronology / resilience | docs/AT-I017-integrated-acceptance.md | Unknown exposure must not be treated as flat; recovery remains halted |
| Research acceptance | autotrader/pullback_acceptance.py::assess_fixture; docs/AT-M010-pullback-frozen-acceptance.md | No real candidate selected; assertions are not authenticated evidence |

Not a full repository security scan. Other stacked draft branches (including
R002 and R003) may not be integrated here. Independent protection of main,
code owners, identity custody, qualified data and release controls remain
open according to the master plan. No claim that any proposed controls
below operate on a real terminal.

## 2. Proposed system and authority boundaries

```
Account owner -> trusted local onboarding / consent review
                 -> immutable mandate + independent active generation
                 -> isolated per-account authority service (default deny)

Market data -> fixed/versioned deterministic strategy -> bounded intent
             LLM offline analysis -> reviewed research proposal only
                                                  (no connector access)

Bound intent + fresh independently obtained account and symbol permissions
             -> independent risk assessment and supervisor challenge
             -> durable reconciliation and atomic reservation
             -> isolated account-bound terminal adapter
             -> official local terminal -> broker
                  ^
                  | independent pause/revoke/stand-down
                  | and separately bounded recovery authority

Broker observations -> durable account-specific reconciliation and ledger
                    -> redacted monitoring / alerts / owner status
```

Arrows represent proposed responsibilities, not deployed integrations.
The adapter is the only proposed path to terminal trade operations. The
strategy, LLM, UI, analytics, research workers, shell helpers and general
agent tooling must not have terminal-control capabilities or credentials.
A valid strategy signal is not consent; consent is not a platform permission;
platform permission is not risk admission. All relevant gates must agree.
A positive fixture result cannot satisfy any of these real gates.

**Asset and data boundaries:** account credentials/session tokens, verified
owner identity, account/platform/server/host binding, signed releases,
mandates and revocation tombstones, risk policy, quote and account evidence,
reservation and reconciliation journal, protective stop state, and audit
records. Never include private account IDs, balances, credentials, terminal
files, token payloads or private market history in GitHub or model prompts.
Use per-account opaque aliases; hashes alone of low-entropy login numbers
do not provide privacy. Separate development data, restricted holdout,
research and execution environments.

### Mandate and permissions

A future real mandate requires authenticated account-owner consent on a
trusted channel (not an LLM/chat message alone), independent approval and
a durable identity/authorization store. It must bind operator/owner,
broker/server, account/platform, verified account mode/currency/position
accounting, terminal host, exact executable/version, release version,
strategy and risk policy, allowlisted instruments and sides, bounded
actions, explicit limits, validity, and a non-replayable version/generation.
Owner scope cannot expand independent risk limits; intersection only.
No default allocation, no automatic risk increases, no signing or custody
via model tools. Any scope expansion, new account, terminal change or
risk-policy change requires a newly reviewed mandate.

The v1 fixture schema intentionally models only generated demo EURUSD/USD,
dedicated flat initial admission, MT5 netting/hedging versus MT4 ticket
normalization, observe-only or synthetic-entry proposals. It excludes
contest/real/unknown modes and cross-account operations, withdrawals,
transfers, deposits, password changes, stop modification, hedging/adding,
flatten or direct orders. MT5 exchange mode and other currencies/instruments
require later deliberate qualification; never infer semantics from account
name or strategy symbol. Account permission flags may be enabled while
the product itself still denies all external action.

Platform facts checked against the official reference on 2026-12-22:

- MT5 [Account Properties](https://www.mql5.com/en/docs/constants/environment_state/accountinformation)
  documents login, account mode, account/EA trade permission, currency
  digits and margin/position accounting; netting differs from hedging.
- MT5 [Terminal Properties](https://www.mql5.com/en/docs/constants/environment_state/terminalstatus)
  and [Program Properties](https://www.mql5.com/en/docs/constants/environment_state/mql5_programm_info)
  expose separate terminal and program permission fields.
- MT4 [Account Properties](https://docs.mql4.com/constants/environment_state/accountinformation)
  documents login, mode and account/EA permission. A separate MT4 adapter
  must map its own terminal and order/ticket semantics; do not reuse MT5's
  position identity assumptions.

These are reference interfaces, **not evidence** that a particular terminal,
broker, account, OS version or unattended connectivity is supported. P003
must use explicit new read-only demo authorization and a compatible host;
P005 separately qualifies MT4. Permission bits are necessary observations,
not proof of owner consent, authenticity or sufficient risk control.
Platform availability, API/EA restrictions, supported hosting/licensing,
data rights, delegated operation and user jurisdiction obligations must be
reviewed for the actual product and broker before release; no bypass of
platform restrictions or claim of regulatory approval.

## 3. Fail-closed state and emergency recovery

| Event | Ordinary entry | Recovery / observation |
|---|---|---|
| Cold start, restart, terminal switch, replacement mandate | Halt until independent reconciliation and reviewed reauthorization | Local journal status; unknown exposure is not flat |
| Active, fresh and all independent checks satisfied | Fixture proposal only today; real dispatch absent | Explicit separate read-only scope for real observations |
| Pause | Deny new entries and revoke queued entry capabilities | No implied cancel, close, stop change or flatten authority |
| Supervisor/risk/permission fault or unknown broker outcome | Persist halt, retire entry capability, alert owner | Reconcile through separately authorized, account-bound recovery, no blind retry |
| Revoke, expiry or account disconnect | Deny ordinary access/intents, invalidate generation, no auto-rearm | Owner retains terminal control; preserve protective stops and audit obligations |

Revocation must be durable, including tombstones, across processes/reboot;
compare monotonic generation and boot/session identity at the final dispatch
boundary and reserve atomically with idempotency keys. Independent clock and
freshness evidence required. Reconcile requests that may already be in flight,
late fills and broker positions; a pause/revoke does not retroactively undo a
sent request. Unknown exposure, an unconfirmed protective stop, an ambiguous
ownership or a failed cancellation must halt and alert. No blanket account
flatten, no touching foreign/manual positions, no automatically removing
protective stops, no unverified retry. If protective action on a known owned
exposure is necessary, it must be bounded by an independently authorized
recovery mandate, verified account/position mapping and current reconciliation.
That recovery path is NOT IMPLEMENTED in P001. A broker outage or platform
permission denial can prevent recovery; alert and owner-controlled recovery
are required. Never promise the kill control will close a position, or that
a stressed loss estimate is a guaranteed maximum loss.

Future execution tests must model the race between revocation and dispatch:
a request whose authorization was revoked before its atomic admission must
not be sent; already admitted/in-flight requests are uncertain until
reconciled. Broker APIs do not participate in the local transaction. A
separate supervisor must stop new entries on missed heartbeats even without
ticks; local terminal/account/permissions must be rechecked per attempt.

## 4. Threat and failure register

Severity is potential impact in a future connected system, not evidence of
an exploitable current live channel. Current P001 countermeasure is a pure
fixture check; the actual enforcement work remains in dependent tickets.

| ID | Severity / threat | Required mitigation and objective negative evidence | Owner / blocker |
|---|---|---|---|
| P1-T01 | Critical: wrong account, server, platform, mode or terminal host | Bind all identities, verify at final boundary; replace each field and deny. Explicitly reject real/contest/unknown, shared/manual exposure. | P001 fixture; P002/P003/P005 actual proof |
| P1-T02 | Critical: credential exfiltration or prompt injection expands authority | No secrets or terminal-control tools in LLM process; isolated broker-only principal and allowlisted IPC; simulate malicious prompt/file/policy input, verify no credential or dispatch capability | P007/P008 custody, security review |
| P1-T03 | Critical: consent forged, replayed, expired or revoked | Authenticated distinct approvals, durable external pins/tombstones, generation and epoch checks; stale version/expiry/restart/revoke tests, anti-rollback storage | P001 fixture; R002/P007/P008 actual trust |
| P1-T04 | Critical: bypass independent risk, supervisor, platform or symbol restrictions | Trailing checks on fresh separately sourced evidence, policy identity, permissions, limits; each false flag and each stale/future sample denies | P001 fixture; P002/P003/R005/R006 actual gate |
| P1-T05 | Critical: duplicate orders or untracked late fill | Durable atomic reservation and idempotency; unknown never flat; duplicate, partial, reordered and ambiguous outcomes remain halted/reconciled | R009/R010/P002/P004/P005 |
| P1-T06 | Critical: emergency flatten creates or changes unowned exposure | Verify ownership/account/position; separate recovery privilege, cancel only owned pending, do not remove stops; no blind netting/retry; zero protective side effects during revoke/unknown | P001 denies recovery; P002/P004/P005 |
| P1-T07 | Critical: open exposure lacks confirmed broker-side stop | Mark OPEN_UNPROTECTED, prohibit new entries; reconcile first; independently authorized bounded recovery or alert; force injected stop rejection/timeout | R009/P004/P005 |
| P1-T08 | Critical: corrupted journal, attacker rollback, process/host crash | Append-only authenticated audit, durable generation/tombstones, atomic close-out and restart halted; inject power/storage/process failures, reject missing/tampered state | R010/P004/P008 |
| P1-T09 | Major: malicious/stale quote or account evidence, time jump, latency | Independent source and monotonic freshness, versioned clock handling, bid/ask, instrument units; future/frozen/contradictory evidence deny | R004/R005/P002/P003 |
| P1-T10 | Major: runaway market/data/tool action, resource contention or multiple processes | Per-account isolation, strict resource and attempt limits, backpressure, single active connector, no acquisition dependency; disconnect/freeze/flood/concurrent-session tests | P004/P008 |
| P1-T11 | Critical: supply-chain or local host compromise | Pinned verified release and dependencies, signed executable/terminal identity, least-privilege host/service account, no shared secrets, credential rotation, independent CI/release controls; tampered binaries must fail | R002/P008 |
| P1-T12 | Major: misleading UI or missing owner alert | Status must distinguish offline fixture/shadow/demo/live, pending/unknown/open unprotected, stale/paused/revoked, manual ownership and planned vs stressed loss; no silent success, no grant-by-click | P007/P009 |
| P1-T13 | Critical: enabling operation before permissions, data rights and user-mode approval | No actual runtime connector by default, explicit read-only approval then distinct demo execution permission; jurisdiction/platform/security review and separate live release decision | P003/P006/P010/R014 |

Do not claim prevention of a malicious same-UID process, root, a compromised
terminal/broker, forged independent evidence, or rollback of a caller's
checkpoint from these tests. Use trusted separate privileges and verify
deployed controls; even a signed report does not prove its content is true.

## 5. Implemented synthetic contract and test trace

`autotrader/delegated_mandate.py::identity` hashes exact immutable typed
fixtures with separate document domains. `assess_fixture` checks three
externally provided fixture checkpoint digests (mandate, authority state,
evidence); evidence binds the exact intent, mandate, authority generation
and observed full account. All references must be fictitious
`fixture-...` tokens. Strict demo USD and EURUSD-only scope, canonical
side tuple, explicit integer base units and USD minor units, bounded lease
and caller-set fixture age, positive caps and stress estimate for entries.
No default risk allocation. Independent risk supplies a separate assertion,
not a sizing calculation. Flat-only checks and no unresolved requests.
Separate account/quote/supervisor/risk time assertions and chronology.
Ordinary observer fixtures do not require a trading permission, but must
have current consent, account binding and fresh connected account evidence.
Actual read-only connectivity is not granted. No recovery action exists.
`restart_halted` constructs halted state; `restrict_state` can only
reduce authority, with epoch changes and monotonic generations; no rearm
or activation helper. The tests inject an externally supplied active
fixture state. No persistent authority service exists.

Every `Decision` has permanent false trading, broker, credential, recovery
and mandate activation flags, even when `fixture_contract_met`.
All assertions are strictly typed. IDs, digests, current UTC milliseconds,
consent, ownership, permission, risk status and externally pinned checkpoint
values are **caller-provided fixture assertions**. No cryptographic real
identity verification, signed owner consent, actual risk-gate integration,
trusted clock, persisted revocation, anti-rollback, atomic broker dispatch,
terminal host validation, telemetry, executable attestation or authentication
of the evidence origin. The fixture cap numbers and lease/age bounds are
only test values, not real account or trading thresholds. This contract
must never be wired to an actual dispatch or account data channel.

Tests: `tests/test_delegated_mandate.py::DelegatedMandateTests`, including:

| Requirement | Covering test functions |
|---|---|
| Fixture remains deny-only | test_positive_fixture_never_authorizes_any_external_action; test_canonical_hash_domains_and_all_bindings_immutable |
| Platform/mode/account/host isolation | test_platform_position_modes_separate_and_positive_fixture_only; test_real_contest_unknown_modes_and_raw_identity_rejected; test_full_account_binding_not_just_account_number; test_unqualified_currency_rejected |
| External trust and anti-replay mechanics | test_external_checkpoints_no_self_authorization; test_wrong_authority_or_replayed_intent_receipt_rejected |
| Monotone restriction and no rearm/recovery | test_pause_halt_revoke_monotone_idempotent_no_resume; test_restart_halted_epoch_and_stale_checkpoint; test_pause_and_revocation_do_not_imply_flatten_authority |
| Owner consent and expiry | test_expiry_boundary_and_owner_consent; test_lease_revision_limits_and_invalid_tuple |
| Scope and actual permission distinction | test_observe_has_no_increase_scope_and_no_disabled_permission_bypass; test_each_platform_permission_and_connection_individually_required |
| Freshness and causal order | test_account_and_observation_freshness_strict; test_quote_supervisor_and_risk_freshness_separate |
| Independent controls and flat reconciliation | test_reconciliation_and_independent_gate_no_bypass |
| Exact caps and model segregation | test_mandate_caps_in_exact_units_and_cents; test_no_llm_actor_strategy_or_risk_mutation_symbol_or_side_expansion; test_strict_input_roles_booleans_and_malformed_digests |

Run offline:
```
python -B -m unittest discover -s tests -p 'test_delegated_mandate.py' -q
```

P001 acceptance is documentation plus passing generated negative controls.
Real approval and all broker operations remain blocked. No existing
tests, strategy/cost/risk assumptions, historical payloads (including
restricted holdout), acquisition, separately running services or Quant Lab
changed. No secrets, orders, broker sessions or deployment touched.

**Next safe ticket: AT-P002 broker-neutral typed adapter and fake broker.**
Define distinct order/deal/position/ticket identities, capability and
account binding, exact unit contracts, deterministic fixture transport,
reconciliation, correlation/idempotency and replay/fault tests. Adapter
must use generated inputs and deny-only outputs. No real terminal SDK
or dispatch implementation; P003 needs explicit read-only user permission.
