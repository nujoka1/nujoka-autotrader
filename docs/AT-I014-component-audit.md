# AT-I014 component audit

Reviewed risk_gate.py, supervisor_interlock.py, journal.py and execution_ledger.py at the AT-I014 base.

| Component | Finding | Decision |
|---|---|---|
| risk_gate.Policy | Daily and drawdown thresholds already defined; configurable | Reuse typed policy; do not silently relax thresholds |
| risk_gate.Snapshot | Caller supplies equity, daily baseline and peak; no provenance or continuity; flat-account admission only | Separate monitoring contract, including non-flat equity; no inference of trusted account state |
| risk_gate.assess | Rejects nonpositive equity as invalid and checks account flags before loss thresholds | Monitor insolvency independently; do not reuse entry decision as monitoring verdict |
| supervisor_interlock | Permanent deny-only halt; preserves first valid reason | Reuse latch; never clear on day rollover or recovery |
| journal.Journal | Idempotent diagnostic events; conflicting IDs rejected; no schema authentication or ownership validation | Do not use as authoritative risk baseline or exposure ledger |
| execution_ledger.Ledger | Legacy simulated lifecycle, startup halt, arm_simulation callable | Do not modify or use as stand-down authority; legacy simulation is not execution-boundary enforcement |

## Monitoring contract decisions

- USD equity including unrealized P/L; explicitly synthetic observations. No balance-only proxy.
- Use UTC day boundaries provisionally; reject unverified day-start equity, external cash flows and account identity changes rather than treating deposits as profit or withdrawals as loss.
- Persist peak and daily baseline provenance before claiming continuity. Missing history is inconclusive and fail-closed. Never reset peak at midnight.
- Bound Decimal magnitude and precision before arithmetic; reject nonfinite values. Negative equity is a loss fault, not an acceptable healthy snapshot.
- Separate account observation availability from event time; use explicit clock and sequence checks. Duplicate identical evidence is idempotent, conflicting evidence is a fault.
- Cost monitoring must use a frozen comparable per-unit cost definition, not gross P/L or raw account currency costs across unequal sizes. Missing samples are inconclusive.
- No statistical calibration claim from a fixed ratio. No autonomous adjustment of risk limits.
- No second exposure writer; no order, flatten or rearm authority.

## Open issues

Critical for eventual live use: caller-supplied baseline authenticity, cash-flow reconciliation, authenticated account identity, actual dispatch-boundary enforcement.
Major: legacy journal schema/ownership, durable baseline recovery, clock synchronization, cost attribution and dependence-aware calibration.
These are not resolved by this audit. Offline fixture implementation is the next stage.
