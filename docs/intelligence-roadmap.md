# AT-I001: Intelligence architecture extension (draft)

Scope: existing AutoTrader only, simulation and offline research. EUR/USD and USD
account assumptions remain the starting scope. No new risk limits, strategy
parameters, credentials, data access, broker actions, training or automatic
promotion are introduced. The completed acquisition inventory reported by the
operator is not evidence of data qualification or a profitable edge.

## Phase 0: evidence and governance

- Keep 2025 onward restricted; never use it to choose a model, threshold or
  candidate. Verify all direct and indirect loader paths reject restricted
  intervals before opening files; existing scheduler restrictions alone do
  not establish this. In particular, inspect `research_replay.main/run_many`:
  the CLI builds partition paths from a month argument, and the function
  opens manifests before checking the development interval. This is a
  blocking review finding, not a claim that reserved data was read.
- Separate read-only research, demo observation and any execution identity.
  Do not give an LLM credentials or access to execution commands. Verify
  actual platform restrictions with approved demo-only integration later.
- Freeze criteria, trial identities, costs, and configurations before each
  study. Record failed and abandoned attempts. Preserve old reports unchanged.
- Define capital risk, operational stand-down, and human promotion rules in
  the existing AT-R roadmap; an LLM must not override any rejection.

## Phase 1: intelligence primitives (this draft)

| Capability | Evidence and status | Acceptance |
| --- | --- | --- |
| Scheduled macro news | Offline `research_admission.assess_news`; 30-minute inclusive pre/post window is a proposed research policy, not proven optimal | Synthetic tests cover both boundaries, missing/late/stale schedules, conflicting release time or impact, duplicate sources/artifacts, malformed events, restricted time |
| LLM governance | `research_admission.review_proposal` accepts only an existing candidate identity and bounded untrusted rationale; never an order or config | Reject unknown candidate, extra fields, invalid rationale; always trading_authorized false |
| Alpha diagnostics | `alpha_diagnostics.summarize` uses side-specific post-cost fills and pre-entry risk, with closed-PnL drawdown and outlier sensitivity | Synthetic arithmetic; undefined ratios remain undefined; no promotion or trading authorization |

Calendar evidence must be derived from independently attributable, immutable,
historically available source artifacts. The caller must normalize event IDs,
currency, impact, timestamps and source IDs, verify source ownership and
hashes, and attest completeness of the coverage window. The policy merely
compares those inputs; two distinct IDs/hashes are not proof of independence.
The 24-hour maximum schedule age is a conservative proposed engineering
assumption, not a fitted or broker-calibrated threshold. A strict IANA timezone conversion helper normalizes supplied wall times and
rejects ambiguous or nonexistent DST times; this does not establish that a
source used the declared timezone. Actual as-of calendar acquisition and
source timestamp/DST reconciliation are NOT IMPLEMENTED by this draft.
No future release outcomes or subsequent calendar revisions may be substituted.
A clear schedule is not permission to enter; existing positions and protective
exits must not be blocked by news entry policy. Unscheduled news, spread,
volatility and quote freshness require separate evidence. No runtime wiring.

Alpha diagnostics use net USD and per-trade R; risk denominators must be
registered before entry. Closed-PnL drawdown is not intratrade or marked-to-market
drawdown. Cash/no-trade samples are valid controls, not evidence of skill.
No Sharpe, Sortino, Calmar, expected shortfall, risk of ruin or deflated Sharpe
is implied by these statistics. Those require appropriately sampled returns,
realistic costs, uncertainty estimation and a preregistered statistical protocol.

## Phase 2: integration gates before expanded historical study

| Severity | Requirement | Objective exit criterion |
| --- | --- | --- |
| Critical | Holdout isolation and data qualification | Every entry point rejects reserved data before opening files; independent timestamp/calendar and integrity evidence for each development partition |
| Critical | Preregistration and reproducibility | Candidate, config, implementation, seed, input manifests and result hashes bound to a single immutable trial receipt; attempted trials retained |
| Critical | Costs and alpha validation | Bid/ask fill parity, realistic commission/slippage/financing, separate measured/assumed provenance; causal baseline plus walk-forward, uncertainty and outlier checks |
| Critical | Macro gate integration | Point-in-time calendar sources qualified; synthetic test demonstrates new entries blocked with unknown/disagreeing evidence; existing position handling remains independent |
| Major | Regime, sessions and liquidity | Causal features, UTC boundaries, detection delay, spread/volatility stress and abstention reports; no retrospectively selected thresholds |
| Major | Opportunity comparison | Preregistered candidate comparison on identical windows and costs, cash benchmark, uncertainty-aware diagnostics; no ranking by raw profit alone |
| Major | Instrument suitability | Compare data quality, liquidity, costs, instrument specifications, currency and margin constraints only after equivalent research inputs exist |
| Major | Model governance | Offline model training with leakage-safe splits; artifact audit and independent review; no automatic promotion, order access or mutable runtime risk parameters |
| Critical | Operational safety (existing AT-R005/009/012) | Independent supervision, stale feed/account stand-down, lifecycle and reconciliation fault injection; calibrated demo evidence before any further deployment discussion |

## Phase 3: future work

Intermarket/portfolio analysis, correlation, exposure limits, strategy decay,
expert-derived hypotheses and controlled learning are research extensions, not
reasons to broaden the first deployment scope. They depend on data quality,
reproducibility and validated economics. A system may abstain indefinitely.
No automatic optimization, live approval or new strategy is delivered here.

Keep this branch stacked on the existing offline integration draft. No changes
to protected tests, loader, existing reports, services, acquisition or trading
code. Full integration remains review-gated.
