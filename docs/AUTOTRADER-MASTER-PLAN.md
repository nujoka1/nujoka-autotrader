# Nujoka AutoTrader — Master Engineering Plan

**Version:** 0.1 (proposed)  
**Evidence as of:** 2026-12-21 (Africa/Lagos)  
**Status:** Documentation-only draft; not trading, research-access or release authorization.  
**Repository:** [nujoka1/nujoka-autotrader](https://github.com/nujoka1/nujoka-autotrader)  
**Baseline main:** [488fe97](https://github.com/nujoka1/nujoka-autotrader/commit/488fe97a7ccf4783187e4c15704e6affb40af2c6).  
**Latest inspected integration draft:** [PR #35](https://github.com/nujoka1/nujoka-autotrader/pull/35), head f6f4227b9408c252aed656023f72c02fdc3b6c9d.  
**Acquisition draft:** [PR #24](https://github.com/nujoka1/nujoka-autotrader/pull/24), head 848d82b9f92a0ead4f38b2872dd122e704f9e77f.

This file is the proposed living navigation and coordination document. Existing [scope](scope.md), [system acceptance](system-acceptance.md), [risk gate](risk-gate.md), protected tests and independently reviewed controls retain authority. Do not interpret this document as modifying them. It consolidates the existing roadmaps, not their evidence or approvals. Promote it to the canonical planning reference after review. The separate Trading--nujoka / Quant Lab project is out of scope. Never read restricted market payloads to update this plan.

## 1. Vision and product objective

Build a dependable, risk-governed trading automation platform that eventually allows a user to delegate the day-to-day operation of trading on their own **MetaTrader 5 (MT5) or MetaTrader 4 (MT4) account** within an explicit, revocable mandate. It should observe markets, identify sufficiently supported opportunities, abstain, manage authorized positions, reconcile broker state, recover from failures, and explain each decision. The user retains ownership of the account, control of risk limits, and the ability to pause or revoke authority. No custody, withdrawal capability, guaranteed profit, unrestricted AI authority or promised maximum loss is part of the design.

The first milestone is much narrower: one EUR/USD, USD-account candidate, on qualified development data, with reproducible after-cost evidence and an independently enforced paper/shadow runtime. Demonstrate safe demo handling only under a separate authorization. Real-money capability is a later product goal, not the current operating mode. A valid outcome is no trade and no candidate promoted. A deadline, code completion, backtest, CI result or demo success is not permission to trade live.

### Success criteria (product, not yet attained)

- User can install a versioned connector, verify its account/server/mode, review a bounded mandate, and opt in separately to an eligible mode. Default is disconnected/offline or read-only; no accidental live activation.
- One deterministic, independent policy controls exposure and rejects stale, ambiguous or unqualified inputs. Strategy/LLM recommendations cannot override it or reach credentials/order APIs.
- Trade lifecycle, protection, reconciliation, audit events and notifications operate within the approved mandate even across failure and restart; unknown exposure is never assumed flat. Pausing blocks new entries; existing protective management and an authorized, reconciled offboarding procedure are distinct operations.
- Users can inspect actual account/strategy status, costs, drawdown, reasons for abstention and all automated actions, and revoke authority. Account funds remain at the broker. No blind flatten or retry on unknown state.
- Release is independently gated by technical safety, economic evidence, broker/terminal compatibility, security, appropriate consumer disclosures and jurisdiction-specific regulatory/legal review. No promise of profitability or risk-free delegation.

## 2. Architecture — one platform, separated authorities

The following is the target architecture; the evidence ledger below distinguishes implemented prototypes from operational components. Retain Python/native Ubuntu for the existing research core. Do not bind strategy research to a particular broker SDK. Use explicit adapter contracts and versioned, typed data, decision, risk and execution receipts.

```mermaid
flowchart TD
  A[Source acquisition and immutable data manifests] --> B[Qualification and development-only stores]
  B --> C[As-of features and context]
  C --> D[Preregistered research and strategy registry]
  D --> E[Independent evaluation and human promotion]
  E --> F[Frozen eligible strategy configuration]
  Q[Broker quote and account observer] --> G[Causal market suitability and opportunity engine]
  C --> G
  F --> G
  L[Bounded offline AI and ML analysis] --> D
  G --> H[Independent risk and permission kernel]
  U[User mandate and account permissions] --> H
  S[Independent supervisor and stand-down] --> H
  H --> J[Durable execution intent and lifecycle gateway]
  J --> K[Simulator or separately authorized broker adapter]
  K --> R[Reconciliation, protection and immutable events]
  R --> S
  R --> O[User dashboard, alerts and audit]
  R --> H
  O --> U
  R --> V[Controlled offline review]
  V --> D
```

| Layer | Responsibility and fail-closed boundary |
|---|---|
| Data acquisition | QDM monthly publication, macro date/vintage collection, bounded retries, checksums, private paths, disk reserve and no concurrent QDM writers. Physical isolation of the reserved period remains an independent gate. |
| Qualification | Reconcile source counts, timestamps, timezone/DST, calendars, quote side, gaps, duplicate/order rules, instrument units, licensing and coverage. Quarantine defects; Parquet and exact M1/M5/M15 plus other approved timeframes derive from qualified inputs only. |
| Feature/context engine | Completed bars only; availability-time joins, session clock, ATR/regime, spread, activity, liquidity proxies, economic-event restrictions and cross-market context. Missing/invalid critical evidence yields abstention. Feed heartbeat is not proof of executable liquidity. |
| Research and alpha | Immutable pre-run trials, candidate versions, realistic costs, time-aware validation, baselines/cash, uncertainties, sensitivity and performance attribution. Offline model artifacts are frozen; no online self-tuning. |
| Decision/opportunity | Emit a bounded candidate proposal or abstention, not an order; a reason and evidence identity for every decision. Prefer no trade over optimistic ranking of incomparable or inadequately evidenced candidates. |
| Independent risk/permissions | Hard account/mandate/terminal/mode/strategy identity checks, risk sizing, exposure/currency concentration, spread, calendar entry restrictions, stale quote/account and supervisor interlock; cannot be overridden by AI or UI. Risk limits require human review, never automatic relaxation. |
| Execution gateway | Atomic reserve plus durable idempotency intent; authenticated single-owner dispatch; typed acknowledgments/fill events and deduplication; partial, late, unexpected and reversing fills; track exposure immediately, broker protection confirmed separately. Reconcile unknown outcomes before any new order or emergency decision. |
| Position management | Confirm broker-side stops, handle OPEN_UNPROTECTED, reconcile manual or external changes, maintain accounting, protective exits and authorized emergency handling. Stop/target and stress losses are not guaranteed bounds. |
| Supervision and recovery | Independent process/clock/heartbeat and persistent deny-only halt; no auto rearm. Recover journals, checkpoints, terminal state, permissions and protection before considering entries. Fail closed if watchdog disappears. |
| Product/operations | User-scoped secure onboarding, read-only dashboard and alerts, opt-in mode controls, audit export, signed releases/rollback, support and incident handling. Isolation across accounts and tenants; no sharing secrets with models or logs. |
| Learning/governance | Offline post-trade review and drift studies; register every attempted variant; new versions repeat gates, require independent human promotion; validated configuration cannot change under a running account. |

### 2.1 MetaTrader architecture (new product requirement, proposed)

**MT5 first, then MT4**, with the existing cTrader research/read-only checkpoint retained as a separate adapter, is the recommended engineering sequence. The user specified the target platforms; the sequence and connector choice are engineering proposals, not approved implementation or account-access decisions.

- **MT5:** evaluate a thin MQL5 Expert Advisor (EA) with a bounded authenticated local adapter to the Python service; compare with the officially documented MetaTrader 5 Python terminal integration for observation, metadata and a separately gated executor. The official reference describes terminal-connected Python access and order/position/history functions; the MQL5 transaction events can arrive out of order. Do not assume native Ubuntu/Wine or Windows cross-process compatibility, broker availability, or an acknowledgment proves filled/protected exposure. Test chosen host/terminal/build/EA configuration explicitly. Support only explicitly qualified account accounting modes (netting versus hedging) and symbol/volume/stop/filling constraints before allowing entries.
- **MT4:** evaluate a separate MQL4 EA built around documented order-ticket APIs, trade permission and context checks, polling/reconciliation and a bounded authenticated bridge. Do not reuse MT5 deal/position semantics or assume the MT5 Python package controls MT4. Independently qualify requotes, stop-level constraints, volume granularity, ticket changes, timeouts and terminal recovery. Do not bypass terminal, broker, user or licensing controls.
- **Common contract:** read-only observer first, simulator adapter second, execution adapter inert by default. Typed request/intent and account/symbol identity; prices/volumes in explicit units; immutable receipt, monotonic availability and execution event clocks; dedupe/expiry, signed config, explicit permission checks, fail-closed counterparty and transport checks; preserve per-platform order/deal/position mapping. Fake adapters and fault injection before real demo. No raw credentials in GitHub, chat, LLM prompts or status logs. User's broker session remains locally controlled.
- **User controls:** specify risk mandate, eligible symbols/mode, strategy version, daily and peak loss admission limits, session/news rules, allowed actions, alert route and revocation. No arbitrary code or commands received from AI or remote UI. Clearly label simulation/demo/live; show account identity and permissions, position protection and unresolved reconciliation. No automated transition to live. Product UI design and integration remain proposed.
- **Hosting:** evaluate locally managed Windows VPS/terminal versus proven supported deployment on Ubuntu; core must remain separately runnable for research. Keep payment/custody/withdrawals out of the service. Prove secure updates/rollback, supervisor independence, reconnect, power loss and restart conditions before any controlled release. Consumer onboarding requires platform/broker terms, data-use rights and jurisdiction-specific legal/compliance review, not merely an EA installation.

Official platform references inspected 2026-12-21: [MT5 Python integration](https://www.mql5.com/en/docs/python_metatrader5), [MQL5 OnTradeTransaction](https://www.mql5.com/en/docs/event_handlers/ontradetransaction), [MT5 netting and hedging](https://www.mql5.com/en/book/automation/account/account_netting_hedge), [MQL4 OrderSend](https://docs.mql4.com/en/trading/ordersend), [MQL4 IsTradeAllowed](https://docs.mql4.com/check/istradeallowed). These establish documented API capabilities, not AutoTrader integration, local platform compatibility or authorization.

## 3. Dataset inventory and boundary

Inventory below is operator-reported unless labeled as repository evidence. A paired manifest and tick file or `structural_only` status is acquisition evidence, not complete source/market-calendar qualification. Do not read restricted observations or derived statistics to verify the plan. Counts are scope/partition metadata only.

| Dataset | Scope and last available evidence | Qualification / next work |
|---|---|---|
| EURUSD raw Dukascopy | 120 monthly partitions reported present for Dec 2016–Nov 2026; 97 development, 23 restricted. | Require independent development inventory hashes, counts, timezone, calendar/coverage and exact conversion; protect restricted partitions physically. |
| EURUSD development Parquet and candles | Earlier operator inventory: in main checkout 1/97 Parquet and 1/97 candle manifest; runtime 3/97 each. Earlier research service reported three monthly research reports (Dec 2016–Feb 2017), not full-history acceptance. Current counts unverified. | Read-only inventory of development roots, isolate new processing/output revision; validate before replay. Do not interrupt running acquisition/research service. |
| GBPUSD supplemental | Target 97 months, Dec 2016–Dec 2024. Supplied latest log covers Jul 2019–Dec 2024: 66 contiguous published months, 49 reused and 17 newly exported; earlier months reported in prior runs, full 97-month inventory pending. | Final inventory, structural validation, qualified source reconciliation. |
| USDJPY supplemental | 97 expected; latest log shows Dec 2016–Feb 2017 present, March 2017 update underway at capture. | Running acquisition; current live state unknown until operator confirms. |
| USDCHF, AUDUSD, USDCAD | 97 each expected; registered UTC Dukascopy TICK instruments in latest log; full published counts unverified. | Continue after USDJPY under same lock, inventory and qualify each. |
| XAUUSD (gold) | 97 expected; previous acquisition order reportedly included gold; full inventory not evidenced by latest log. | Verify all 97 months, resume missing partitions if needed; separate instrument units/contract. |
| Supplemental total | 6 × 97 = 582 expected development partitions, distinct from EURUSD. | No supplemental post-cutoff acquisition requested. Do not process all symbols without data/contract qualification. |
| FRED/ALFRED vintage catalog | 20 series metadata accessible in operator test; FEDFUNDS pilot published, ECBDFR historical vintage returned explicit ALFRED-unavailable HTTP 400. CPI pilot/full-batch completion unverified. PR #23 implements qualification-only pilot/batch and explicit unavailable marker. Date-only observations not intraday availability. | Verify pilot bundles and independent vintage completeness/rights, account for gaps; continue only qualified historical vintage acquisition; no latest-revision data used as historical substitute. |
| Economic event calendar | P0; BLS, Federal Reserve, ECB, Eurostat and independently attributable historical timestamp sources proposed; synthetic schedule qualification and policy on draft branches, real calendar completeness/availability unverified. | Independently reconcile scheduled publication times and historical schedule versions, UTC/DST, rescheduling, coverage and rights. FRED observation dates alone are insufficient. |
| Positioning / CFTC COT | P1, proposed in source registry; no qualified availability evidence. | Contract mapping, release lags, rights and causal join before admission. Optional; not required for first candidate. |
| Broker market/account specification, live quotes, actual demo fills | Existing cTrader read-only probe/normalization and observer are not calibrated execution evidence. MT5/MT4 integration, measured spread/slippage/latency/swaps/commission, broker symbol/account rules and demo fills still pending. | Separately authorized read-only then demo calibration; compare simulation with actual fills under same contract; no real-money operation. |
| Future cross-asset inputs | Equity indices, futures, stocks, metals or other pairs not authorized as research/execution extensions by this plan. | New instrument/data rights, contract/unit and economic studies; avoid assuming FX strategy transfer. |

The fixed macro catalogue in PR #23 includes FEDFUNDS, DFEDTARU, DFEDTARL, ECBDFR, CPIAUCSL, CPILFESL, PCEPI, PCEPILFE, PAYEMS, UNRATE, ICSA, GDPC1, INDPRO, DGS2, DGS10, T10Y2Y, VIXCLS, DTWEXBGS, DEXUSEU and DCOILWTICO, on the qualification range 2015–2024. See [macro batch plan](https://github.com/nujoka1/nujoka-autotrader/blob/00d2d74785507253db54447edff73fec101f0949/docs/at-d002-macro-batch.md) and [macro catalogue](https://github.com/nujoka1/nujoka-autotrader/blob/00d2d74785507253db54447edff73fec101f0949/autotrader/macro_catalogue.py). The private data output root is intentionally not the research warehouse; don't put an API key or private source files in GitHub.

**Development:** [2016-12-01, 2025-01-01) UTC for market research. Macro warm-up begins 2015-01-01 with availability-time constraints. **Restricted:** all market data from 2025-01-01 onward. The older audit distinguishes an intended holdout [2025-01-01, 2026-09-01) from a previously flagged retrospective/quarantined interval [2026-09-01, 2026-12-01); untouched holdout status is not independently established. Do not use either interval, any restricted report or any derived statistic for development/threshold selection, even if legacy reports exist. Establish independent custody and enforce rejection before payload/manifest access. Only a separately ratified final evaluation protocol may authorize sealed evaluation. See open [issue #13](https://github.com/nujoka1/nujoka-autotrader/issues/13).

## 4. Strategy research and statistical process

Baseline hypotheses: no-trade/cash, existing causal trend, breakout, mean reversion, regime-filtered breakout and documented exploratory EMA/ATR-style hypotheses (new variants must be independently preregistered; do not treat an idea as implemented). Existing legacy research and exploratory reports are not release evidence. The proposed Warrior-inspired momentum-pullback workstream below adds a candidate family, not a replacement or proven edge.

### 4.1 Momentum-pullback research contract (AT-M series)

EUR/USD initially, M1 trigger and completed M5 context. Use a deterministic causal state machine: session/context -> directional impulse normalized by prior ATR -> bounded shallow retracement with observable contraction -> continuation confirmation -> candidate intent -> independent gate. Mirror long/short definitions explicitly; separate failed setups from absence of data. No construction using future swing pivots, incomplete higher-timeframe bars, same-tick retrospective fills, or hindsight-selected sessions. Define boundaries, warmup/gap reset, trigger expiry, stale quotes and spread disqualification before any trial. Use exact bid/ask fill/stop/target semantics, not mid-price assumed fills. Stop beyond pullback extreme plus explicitly modeled buffer; do not double count spread. Target and time/momentum exits are independent ablations, not a tuned bundle. A fixed 2R target or 5-minute example is only a pre-registration hypothesis. No fixed numerical parameter grid is authorized here.

Test session/range-expansion and relative tick-count measures against prior comparable observations; quote activity is not centralized volume or executable depth. Separate moderate liquid momentum from extreme volatility/wide spreads. Use timezone-aware session rules (London/New York local clocks; UTC conversion/DST); historical market holiday and rollover evidence remains needed. Preserve existing news restriction proposal (inclusive +/-30 minutes on relevant verified major events; if missing/conflicting, abstain from entries; never block protective exits). No exception for event-driven entry without separately qualified policy. Source stock float, opening-gap selection, dollar-price levels and aggressive risk policies are not imported; round FX levels are optional distinct hypotheses. One-trade-per-day or consecutive-loss constraints are hypotheses only; persistent deny-only risk implementation and existing risk limits remain authoritative until independent approval.

### 4.2 Research protocol and promotion

- Freeze data hashes, candidate/implementation/config hashes, exact units/features/availability semantics, seeds, cost model and candidate universe before each trial. Log failed, abandoned and invalid trials. Include plain baselines and cash; account all transaction costs (spread, commission, slippage/latency, swaps/financing, margin, currency conversion). Distinguish measured from assumed inputs and run realistic adverse cost stresses.
- Purged, chronological walk-forward using development data only; embargo reflects label/exposure overlap; evaluate regime, session, direction, year, sample coverage, turnover and selection effects. Use block/dependence-aware uncertainty, null/planted-edge checks, prespecified multiple-testing treatment, sensitivity, concentration/outlier removal, marked-to-market drawdown and absolute exposure. A nominal R multiple, win rate, profit factor or headline returns alone are not evidence of an edge.
- Require a frozen candidate with documented acceptance criteria and independent review; no threshold can be invented after seeing results. Reserved period is never an iterative parameter search. Any unresolved data leakage, inconclusive result, inadequate statistical evidence or negative after-cost results blocks promotion.
- ML baseline labels are proxy price movements, not proof of executable net returns; optional meta-filter must show incremental after-cost benefit over constant-prevalence/no-ML controls under leakage-safe splits. LLM is a catalog-only analyst, never credential holder/executor or live tuner; model/config version changes repeat the acceptance gates offline.
- A risk or drift monitor is not a profitable strategy. Current drift V2 result documented on the stack is no selected candidate; keep deny-only drift policy and do not claim calibrated promotion.

Strategy-source notes: two user-provided documents ("Extracting the Best from the Warrior Trading PDFs" and "AutoTrader Strategy Module: Adapting the Warrior Trading Ideas") were reviewed as secondary hypothesis summaries; original PDFs/results not independently verified. No reported trader returns are accepted as evidence. Market-structure reference: [Chaboud, Rime & Sushko (2023), BIS Working Paper 1094](https://www.bis.org/publications/working-paper-1094-foreign-exchange-market). Statistical reference: [Bailey et al. (2017), Probability of Backtest Overfitting](https://scholarworks.wmich.edu/math_pubs/42/). Neither validates this candidate.

## 5. Ticket ledger and status definitions

**Documented / main** = repository source/document exists at main, not verified on user's running checkout. **Draft-CI** = independent GitHub workflow results observed green for the pinned draft head, not merged or qualified. **Partial** = bounded prototype/known missing acceptance. **Pending** = planned with no implementation evidence in the inspected scope. **Unverified** = no adequate inspection/evidence. A ticket remains open until objective gates are independently met. See Appendix A for every observed PR, source SHA and CI snapshot. No percentages based on raw test counts. Dependency arrows below are planning requirements; they do not imply closure or automatic merge. Legacy dependencies are reconstructed as engineering sequencing (not original historical specification).

### 5.1 Existing foundation and legacy research tickets

| Ticket | Scope | Dependency / acceptance still needed | Evidence / status |
|---|---|---|---|
| AT-000 | Isolated simulation foundation | Scope approval; no live operation | 65a2278, docs/scope.md; main |
| AT-001 | Offline replay | 000; causal timestamps and tests | 66e57fe, docs/at-001.md; main |
| AT-002 | Strategy baselines | 001; economic qualification | 9251b38, docs/at-002-003.md; main |
| AT-003 | Hypothetical sizing | 002; broker-specific constraints/actual costs | 9251b38; main |
| AT-004 | Directional benchmark | 002; realistic delayed fills | 9d84515, docs/at-004.md; main |
| AT-005 | Account benchmark, cost and exploratory screening | 003,004; qualified development inputs, no reuse of restricted exploratory reports | 25cc754/f350e24, docs/at-005.md; main, exploratory |
| AT-006 | Read-only normalization, history decoder/archive | 000; approved observer compatibility, integrity and coverage | 402a0bd/4211b6b, docs/tick-archive.md; main |
| AT-007 | Archive audits and streaming candles | 006; closure evidence not inferred from missing data | 3855a89, docs/archive-audit.md; main |
| AT-008 | QDM acquisition pilot and CSV validation | 007; independent provenance, calendar reconciliation | 3a977fd/d2fa834, docs/qdm-pilot-acceptance.md; main |
| AT-009 | Warehouse / local recovery foundation | 008; exact source parity and qualified stores | 689da72/b60bb4b, docs/warehouse.md; main |
| AT-010 | Persistent candles | 009; exact units and source validation | a8d62ea, docs/candle-store.md; main |
| AT-011 | Coverage diagnostics | 009,010; calendar and gap evidence | a8d62ea; main |
| AT-012 | Bid/ask deterministic tick execution | 010; execution friction and mark-to-market parity | f546b44, docs/tick-execution.md; main |
| AT-013 | Integrated replay | 010,012; direct development admission and immutable trial binding | 3ef5e46, docs/research-replay.md; main |
| AT-014 | Regime classification | 010,013; unseen regime validation and detection delay | 1249a15, docs/regime.md; main |
| AT-015 | Chronological walk-forward | 013,014; qualified development, statistical gates | ae1ee54, docs/walk-forward.md; main |
| AT-016 | Logistic baseline | 015; executable labels and incremental after-cost evidence | 020aced, docs/ml-baseline.md; main |
| AT-017A | Independent risk admission | 003,012; independent operational enforcement | 76c2ec6, docs/risk-gate.md; main |
| AT-017B | Durable ledger | 017A; crash and broker idempotency proof | 328c353, docs/execution-ledger.md; main |
| AT-017C | Read-only reconciliation | 017B; authenticated account/position state | 96e3550, docs/broker-reconciliation.md; main |
| AT-017D | Bounded paper runtime | 017A–C; real-data end-to-end, independent watchdog | b9afe19, docs/shadow-runtime.md; main |
| AT-018A | Warehouse CI and synthetic acceptance | 008–017D; actual historical and production acceptance separate | f0da781, docs/system-acceptance.md; main |
| AT-018B | Identifier not found in inspected main commit headings/docs | Do not infer scope or completion; reconcile if found | Unverified |
| AT-018C | Shared-pass experiments/stress reporting | 012,013; trial and cost qualification | 47c1fea, docs/experiments.md; main |
| AT-018D | Hierarchical exact candle aggregation | 010; parity on qualified data | 6faa768, docs/candle-performance.md; main |
| AT-018E | Bounded resumable processing | 009,018D; separate output revisions | 577e278, docs/history-processing.md; main |
| AT-018F | Capital-aware replay | 012,017A; measured cost/margin, conversion | 3be4619, docs/capital-replay.md; main |
| AT-018G | Row parity and coverage | 008,009; independent session/calendar qualification | c08b13a, docs/calendar-audit.md; main |
| AT-018H | Continuous processing | 018E; bounded service and health evidence | 434397e, docs/history-service.md; main |
| AT-018I | Kernel-managed processing recovery | 018H; physical durability and concurrency | 19afd7c, docs/processing-recovery.md; main |
| AT-018J | systemd history service/watchdog | 018H/I; not a trading-runtime supervisor | 050a428, docs/systemd-history.md; main |
| AT-018K | QDM interrupted publication recovery | 008,018I; preserve staging | 941e749, docs/qdm-recovery.md; main |
| AT-018K2 | Integrated failure injection | 018K,018A; operational fault coverage still needs proof | cd2c4f0, docs/failure-injection.md; main |
| AT-019A | Incremental scheduler | 018E/H; separate source fingerprints and receipts | 8f78a6f, docs/incremental-scheduler.md; main |
| AT-019B | Experiment receipts | 019A; pre-run complete attempted-trial registry elsewhere | ff435ea, docs/experiment-registry.md; main |
| AT-019C | Multi-month aggregation | 019B; full qualified reports and exact evidence binding | 488fe97 canonical main, docs/experiment-aggregation.md; PR #2 alternative review only, do not merge duplicate |
| AT-019D | Adverse execution scenarios | 019C; measured costs and review before integration | feat/at-019d-execution-stress d115b43; separate branch, not confirmed merged |
| AT-019E | Causal regime attribution | 019D,014; chronology and comparability | feat/at-019e-regime-attribution cedd02a; separate branch |
| AT-019F | Parameter robustness | 019E,015; trial control and uncertainty | feat/at-019f-robustness c406a1a; separate branch |
| AT-019G | Development acceptance screen | 019F; signed independent gates | feat/at-019g-acceptance-screen bde994e; separate branch |
| AT-020A | Purged ML walk-forward | 016,019G; economic labels and no-ML controls | feat/at-020a-ml-walk-forward 40f66c8; separate branch |

Main commit references are navigable via the repository commit log; unreconciled branch work must be reviewed rather than presumed included in main. No new local test run in this documentation task.

### 5.2 Revised governance and research roadmap (AT-R)

Source: [AT-R001 revised roadmap](https://github.com/nujoka1/nujoka-autotrader/blob/4206a3927e85d1d4e3e6a82b08d1766324c135af/docs/at-r001-revised-roadmap.md). It contains the original thirty colleague requirements T-001–T-030, reconciliation, and dependency order; retain that full mapping in its versioned file. The mapping below consolidates work without closing any original requirement.

| ID | Objective | Depends on | Evidence and remaining acceptance |
|---|---|---|---|
| R001 | Revised roadmap | Scope | PR #3 Draft-CI; approval and ledger reconciliation pending |
| R002 | Governance/holdout, T-001/004/007 | R001 | PR #4/#11, #16/#17/#37–#42 + issue #13; application negative tests and evidence crosswalk exist; critical: main metadata reports protection and required checks off; independent identity, physical seal, owner-admin enforcement and historical contamination audit open |
| R003 | Pre-run trial receipts and frozen signed gates, T-002/003/016 | R002 | PR #5/#11 and #43 Draft-CI; #44 content-bound synthetic receipt and exact report replay locally tested; independent signed authorization, verified Git/environment provenance, actual runner admission and explicit recovery remain open |
| R004 | Data qualification and typed units, T-005/006/008 | R002 | PR #6/#11 Draft-CI; exact provenance, timezone, calendar, data quarantine and conversion property tests across all qualified partitions |
| R005 | Independent supervisor, freshness, T-020/021 | R002 | PR #7/#11/#29 Draft-CI; independent real-runtime interlock, verified clocks/IPC and blocked feed tests |
| R006 | Cost/sizing, T-009/011/019 | R003,R004 | PR #8/#11/#27/#30 Draft-CI; cost/lot/step/margin/account currency, stress re-runs, no rounding up, five hypothetical capital sizes, broker data |
| R007 | Research/statistical harness, T-013/014/015/016 | R003,R004,R006 | PR #9/#11 and legacy research branches; null/planted-edge, purge, bootstrap, multiplicity, yearly/regime attribution and stress with complete trial accounting |
| R008 | Baseline and strategy candidates, T-012/015 | R007 | PR #10/#11 Draft-CI; full preregistered qualified after-cost annual/regime evidence, sensitivity and concentration checks. AT-M candidate family joins here |
| R009 | Execution lifecycle and restart, T-022–025 | R005 | PR #28/#33–35 Draft-CI; external reconciliation and protected OPEN_UNPROTECTED handling, unknown-state/multiprocess/late fills fault tests |
| R010 | Reproducibility and stand-down, T-026/027 | R003,R005,R009 | PR #30–35 Draft-CI; hash-bound parity, independent custody, persistent halt, cross-store durability and calibrated drift |
| R011 | Calendar intelligence and optional ML, T-015/017 | R008 | PR #12/#15–21/#23 and #25–26; issue #14 remains open; as-of data and incremental ML value before integration |
| R012 | Authorized demo calibration/viability, T-010/019 | R006,R009,R010 | Pending separate authorization and measured fills; no live funds; platform P003–P006 |
| R013 | Independent holdout and shadow, T-018/028 | R008,R010,R012 | Pending; sealed candidate, signed protocol, independent evaluation, sustained shadow and adequate evidence; inconclusive means block |
| R014 | Release eligibility/canary, T-029/030 | R013 | Pending; pre-canary controls and post-canary evaluation separate. No automatic or deadline-based launch |

### 5.3 Intelligence, operational and data work (existing AT-I / AT-FI / AT-D)

These are the observed draft workstreams, not a claim of merged implementation. Keep stack dependencies aligned with Appendix A. R-level gates remain mandatory across them.

| ID | Objective | Depends on | Evidence / open acceptance |
|---|---|---|---|
| FI-001 | 18-pillar intelligence gap audit | R002–008 integration | [audit](https://github.com/nujoka1/nujoka-autotrader/blob/e6b81c752e3ca69e166555ebf12ac441466289df/docs/at-fi-001-audit.md); review pending, no operational certification |
| FI-002 | Financial data-source registry | FI-001,R004 | [registry](https://github.com/nujoka1/nujoka-autotrader/blob/e6b81c752e3ca69e166555ebf12ac441466289df/docs/at-fi-002-data-sources.md); source approvals and data rights pending |
| FI-007 | CPI vintage pilot | FI-002 | PR #15 Draft-CI; authenticated local pilot/output qualification pending confirmation |
| D001 | 20-series macro catalogue | FI-007 | PR #22 Draft-CI; metadata and vintage completeness pending |
| D002C/D | Bounded macro collection and batch | D001 | PR #23 Draft-CI; real batch inventory, unavailable-marker and independent availability/rights evidence |
| D003 | Supplemental QDM context | AT-008,R004 | PR #24 Draft-CI; local 30 tests and actual retry success operator-reported; 582 expected partitions, still downloading/qualifying |
| I001 | Offline intelligence foundation, macro gate/LLM/alpha | R002–R008 integration | PR #12 Draft-CI; no runtime authorization |
| I002 | Historical macro calendar qualification | I001, issue #13 | Open issue #14; actual as-of artifact/source coverage and independence pending |
| I003 | Direct replay and ML boundary | I001,R002 | PR #16 Draft-CI; compatibility and every direct path review remains |
| I004 | Independent holdout isolation | I003 | PR #17/#37–#41 Draft-CI (offline + warehouse passed); #42 consolidated evidence and owner gates; synthetic canary not real host seal, issue #13 open |
| I005 | Macro schedule qualification | I004,I002 | PR #18 Draft-CI; actual timestamps/rights/source lineage not independently attested |
| I006 | As-of news abstention in replay | I005 | PR #19 Draft-CI; real calendar and trusted store needed; protective exits independent |
| I007 | Causal session clock | I006 | PR #20 Draft-CI; broker holidays, rollover and actual session economics unqualified |
| I008 | Volatility/quote quality | I007 | PR #21 Draft-CI; actual calibration, executable depth and market suitability unqualified |
| I009 | Opportunity screening/ranking | I008,R007 | PR #25 Draft-CI; comparability/provenance/cost completeness, portfolio later |
| I010 | Causal decision integration | I009,I006 | PR #26 Draft-CI; persistent audit and real calibration incomplete |
| I011 | Decision-to-risk admission | I010,R006 | PR #27 Draft-CI; authenticated account and risk authority pending |
| I012 | Execution lifecycle safety | I011,R009 | PR #28 Draft-CI; actual broker stop, ownership/reconciliation and durable dispatch pending |
| I013 | Independent supervision | I012,R005 | PR #29 Draft-CI; real dispatch interlock, clock/IPC provenance, continuous runtime tests pending |
| I014 | Equity/cost stand-down | I013 | PR #30 Draft-CI; baseline qualification, empirical calibration needed, deny-only |
| I015 | Monitoring continuity/recovery | I014 | PR #31 Draft-CI; sustained durable monitoring and fault coverage unqualified |
| I016 | Statistical drift | I015,R007 | PR #32 workflows green including Drift V2 calibration; [observed V2 outcome](https://github.com/nujoka1/nujoka-autotrader/blob/f6f4227b9408c252aed656023f72c02fdc3b6c9d/docs/AT-I016-v2-observed-outcome.md) no candidate selected; no detector qualified; do not clear halt |
| I017 | Integrated offline acceptance, cross-store binding and exposure accounting | I016,I012–I015 | PR #33–35 Draft-CI; latest #35 reports 116 selected local tests; both CI workflows green. Persistent chronology, unexpected/reverse fills hardened, but complete integrated acceptance, multiposition broker reconciliation, physical durability and independently authenticated evidence remain open |

Full IDs above use AT- prefixes (e.g. AT-I017); unlisted FI/D numbers are not invented or assumed missing from the universe. Search repository history and add any discovered authoritative ticket, with evidence, before claiming a complete historical ticket inventory.

### 5.4 New research tickets (proposed, not started)

| ID | Objective | Depends on | Objective acceptance / stop condition |
|---|---|---|---|
| AT-M001 | Specify deterministic impulse/retracement state machine | R003,R004 | Frozen definitions, state transitions, warm-up/expiry, symmetric long/short, no future pivot; synthetic fixtures |
| AT-M002 | Causal M1/M5 feature/availability contract | M001,AT-018D,R004 | Exact quote-side/bar aggregation, completed M5 only, DST/gap reset, no future features; parity fixtures |
| AT-M003 | Session/regime/liquidity gate variants | M002,I007,I008 | Prior-only baselines, spread/activity and news-independent abstention; exact session/DST boundaries; no inference of market depth |
| AT-M004 | Continuation confirmation | M001–003 | Trigger acceptance after observed confirmation, expired setup rejected, tick-count/range proxy ablation; no same-bar hindsight |
| AT-M005 | Stops, targets, time and momentum exits | M004,R006 | Executable bid/ask, protective stop precedence, cost-aware sizing, individually preregistered exit variants; ambiguous ticks/gaps modeled conservatively |
| AT-M006 | News restriction integration | I002,I005,I006,M004 | Verified as-of schedule; inclusive +/-30-minute policy tests, missing evidence blocks entries; protective exits unaffected |
| AT-M007 | Consecutive-loss rule hypothesis | R005,R009,R010,M005 | Persist loss count across restart, explicit reset authorization, no uncontrolled policy changes; evaluate incremental trade-off offline; cannot loosen risk gates |
| AT-M008 | Preregistered comparative research | M001–007,R007,R008 | Fixed candidate budget plus cash/baseline, cost stresses, yearly/regime metrics, transparent negative results; no restricted access |
| AT-M009 | Cross-market context ablation | M008,D003,R004 | Only qualified synchronized availability-time data, missing/stale feature handling, compare incremental after-cost evidence; no unvalidated transfer |
| AT-M010 | Frozen candidate acceptance | M008, optional M009,R013 | Single sealed candidate/version, independent review; no candidate promotion if negative/inconclusive; paper qualification only after authorization |

### 5.5 New platform/product tickets (proposed, not started)

| ID | Objective | Depends on | Objective acceptance / failure conditions |
|---|---|---|---|
| AT-P001 | Delegated-trading threat model and mandate | R001,R002 | Define account ownership, mode, bounded authority, revoke/pause, privilege isolation and security/compliance review path; no custody or model credentials |
| AT-P002 | Broker-neutral typed adapter and fake broker | P001,R009,I017 | Deterministic simulator/contract tests, order/deal/position model, correlation and idempotency, replay parity; no actual dispatch implementation enabled |
| AT-P003 | MT5 read-only feasibility, local terminal host | P002,R005 | Explicit user approval before connecting demo; verified account/mode/terminal/symbol specifics, quote freshness, permissions and host proof. No order call; observe netting/hedging restrictions |
| AT-P004 | MT5 EA/terminal adapter synthetic fault suite | P002,P003,R009,R010 | Fake server, out-of-order transactions, partial/late/reverse fills, unknown request outcome, SL confirmation, stale/locked/disabled state, reconnect/restart and duplicate intent tests, deny by default |
| AT-P005 | MT4 isolated MQL4 connector and adapter parity | P002,P004 | Separate ticket semantics, context/permission/volume/price/stop/requote handling, disconnect/polling/recovery; compile/test on supported terminal; independently qualified read-only first |
| AT-P006 | Dedicated demo execution calibration | P003/P004 for MT5; P005 for MT4; R012 approval | Separate explicit demo order authorization; measured fills/costs/latency/financing, reconciliation and protection; loss estimates not guarantees; no live funds |
| AT-P007 | User onboarding, account status, alerts, revoke | P001,P002,R010 | Secure isolated per-account configuration, clear mode/permissions/status, auditable mandate, alerts/kill new-entry flow, restart-halted; unauthorized account/mode negative tests; no order channel exposed to LLM |
| AT-P008 | Secure deployment and operations | P004/P005,P007,R010 | Signed artifact/version, credential storage/redaction, per-account isolation, host/terminal version matrix, rollback, independent supervisor and crash/reboot/disconnect tests, support runbook and longevity evidence |
| AT-P009 | Shadow/demo user acceptance and readiness | P006,P007,P008,R013 | Sustained forward observation, authorized demo outcomes and uncertainty, complete journal/protection/revocation tests, independent evidence review; no production authorization |
| AT-P010 | Separate release and controlled canary approval | P009,R014 | Legal/compliance/platform rights and security review, independent signed eligibility, explicit per-account owner authorization. Human decision required; no automatic launch. Post-canary monitoring/calibration evaluated separately before expansion |

P-series order is proposed, scope can be narrowed to MT5 first without weakening common gates. Do not treat MT4 support as ready because MT5 passes. cTrader read-only remains existing research compatibility, not a required deployment dependency. Product features that do not improve safety, evidence or user control must justify their complexity.

## 6. Release gates, risks and limitations

All gates are fail-closed. Acceptance thresholds must be derived from an independently approved protocol rather than a retrospective fit. The existing illustrative paper risk defaults (0.25% nominal risk per trade, 1% daily loss admission block, 5% peak drawdown block, 1x nominal leverage cap) are documented assumptions, not user-specific investment recommendations or guaranteed loss limits; do not relax them automatically, including when a minimum lot is incompatible. Verify values against the active approved configuration and risk gate before tests, and require separate human review for any change. Never trade to meet a deadline. Real order placement is outside current scope.

| Gate | Minimum evidence | Current assessment |
|---|---|---|
| G0 governance | Reviewed scope, identity/least privilege, immutable config/protocol, independent protected test and branch controls; no restricted use | Critical blocker: #13, host isolation and branch enforcement unverified |
| G1 data | Qualified development manifests, calendar/timestamp evidence, exact typed units, data rights, real macro provenance and missing-data semantics | Open: structural acquisition only; #14 real macro-calendar evidence |
| G2 deterministic correctness | Reproducible source/config/data/schema/model/seed hashes, parity, all CI, newly reviewed acceptance tests, trial registry | Draft test evidence available; no full real-data integrated acceptance |
| G3 economic research | Preregistered walk-forward, realistic measured/assumed friction, stress/uncertainty and sample adequacy, no cherry-picking; candidate may fail | No proven after-cost edge; drift candidate not qualified |
| G4 runtime safety | Independent wall-clock supervisor/dispatch interlock; signed permissions, atomic intent, reconciled protected exposure; fault/restart/crash/duplicate/reverse-fill and journal tests | Synthetic prototypes, latest #35 green; actual broker/physical recovery and cross-store atomicity not certified |
| G5 read-only / demo | Separately authorized scoped terminal and account, platform conformance, actual demo cost/stop/reconcile/failure outcomes | Not established; no demo order authority in this plan |
| G6 sealed/forward qualification | Independent final evaluation on a ratified sealed candidate, sustained shadow/demo with frozen config; inconclusive blocks | Pending R013; no holdout reads authorized here |
| G7 user/product release | Deployment security, privacy/isolation, revocation and UX acceptance; legal/compliance and broker/platform review, independent sign-off, user consent | Pending P009/P010; release not authorized |
| G8 pre-canary and post-canary | Separate future authorization; pre-canary protection and eligibility precede any authorized canary; actual post-canary observations and stop conditions precede further expansion | Not started; no real-money canary implied |

| Severity | Outstanding risk | Required mitigation |
|---|---|---|
| Critical | Holdout leakage, indirect readers/legacy reports, physical isolation unresolved | #13; independent OS identity and canary kernel denial; before any price/manifest reads; audit previous exposure without consuming restricted market values |
| Critical | Incorrect macro timing or unqualified calendar | #14; immutable historical as-of evidence, second-source timestamp checks, DST, block new entries when uncertain |
| Critical | Unknown broker state, unprotected/reverse exposure, stale quote/account, lost watchdog | I012–I017/R009/P004/P005, authenticated post-execution evidence, protection confirmation, no blind retries/flattening/rearm |
| Critical | Credential leakage, unintended live account or wrong-user dispatch | P001–P008; no LLM secrets/orders, identity binding, default deny, local user-controlled permissions, transport and tenant security tests |
| Critical | Trading without credible net edge or approved risk constraints | R006–R008, R012–R014; realistic adverse costs, immutable protocols, independent gate and no action if insufficient evidence |
| Major | Acquisition interruption and limited storage/resources | D003 retry only exact transient license connectivity failure; 100 GiB reserve, preserve checkpoints, one QDM writer; unknown error stops. Monitor without interfering |
| Major | Cross-asset leakage, unit/contract mismatch, false liquidity proxy | R004/I008/M009; qualified instrument-specific features and availability-aware joins; no volume/depth assumptions |
| Major | Unreviewed stacked branches, incompatible schema/replay changes | Review each dependency/diff and disallow weakening protected tests. New isolated output roots per source/config; bisection and migration decisions reviewed; do not merge duplicate PR #2 |
| Major | Cross-store crash durability and unauthenticated reconciliation/monitoring | I017; fault injection at each publication boundary, independently controlled checkpoints and real broker evidence |
| Major | Broker/platform incompatibility, terminal downtime, user offboarding | P003–P008; explicit compatibility matrix, recovery, versioning, permissions and legal review; no unsupported runtime claims |
| Major | Statistical drift calibration failed to select a candidate | I016; preserve deny-only gate, independent protocol review, no automatic recalibration or promotion |
| Major | Small-account minimum lot and stressed loss feasibility | R006/R012; reject if constraints cannot be met; do not widen mandate or leverage to force activity |

## 7. Current work and dependency-ordered execution

**Status as reported 2026-12-21:** the supplemental QDM acquisition is running independently and has demonstrated one real license-connectivity export retry. Existing research service and current checkout are not to be stopped or modified. Latest offline I017 PR #35 and boundary-hardening PR #37 have green offline and warehouse CI but remain drafts, not qualified. PR #38 scheduler/report admission also has green required CI; PR #39 standalone registry/aggregation admission has green required CI; PR #40 legacy reader admission has green required CI; PR #41 range/output admission passed both workflows. PR #42 consolidates control evidence and documents the verified main protection gap and passed both workflows; PR #43 versioned synthetic trial lifecycle passed both workflows; PR #44 binds synthetic candidate, configuration, protocol, source fingerprints, deterministic input and exact output bytes with local tests, not real research authorization. No branch settings or host implementation changed. Open governance/holdout issue #13 and macro-calendar issue #14 remain critical. Current main is an earlier baseline, not the union of draft stacks. No verified profitable edge, no live-ready adapter, no authorization for real-money trades.

**Single highest-priority blocking gate:** AT-R002/AT-I004 issue #13 — independent owner/host isolation and repository protection. [PR #42](https://github.com/nujoka1/nujoka-autotrader/pull/42) consolidates [H1–H5 and test evidence](https://github.com/nujoka1/nujoka-autotrader/blob/71b0742efdc93190b36ec85ddb5607a0a3c94444/docs/holdout-control-evidence.md); PRs #37–#42 passed both required-in-plan workflows. Main is reported unprotected with status-check enforcement off; detailed protection API denied, no settings changed. Do not broaden data-driven research, deploy, or touch acquisition while these gates remain unverified.

**Single next safe engineering task:** AT-R003 — define and test the independent signed preregistration/acceptance contract, including signer role separation, canonical receipt binding, replay/revocation denial and explicit reviewed pending-attempt disposition. Use test-only identities/keys and fixtures; never treat test signatures or declared source revisions as real approval. Preserve protected tests and frozen thresholds; do not retroactively register prior runs or wire actual research runners while R002 remains blocking. No human terminal command needed yet; owner/admin and host prerequisites remain.

| Sequence | Workstream | Can proceed while acquisition runs? | Exit criterion |
|---:|---|---|---|
| 0 | Review/ratify this plan, coordinate the existing PR stack, preserve scopes and source/output fingerprints | Yes, documentation only | Owner review; no merge unless independently approved; record evidence pointers |
| 1 | R002/I003/I004 #13 boundary and R003 signed preregistration requirements | Yes, synthetic/isolated checks only; host enforcement may need a separate maintenance window | Independent protection before access; all attempted trials recorded; no weakening tests |
| 2 | D003 complete/check inventory, FI-007/D002 metadata and macro qualification, I002/I005 #14 | Acquisition continues separately; metadata review and completed development partitions only under proper read access | Verified required inventory, quarantine/source/calendar/rights evidence; no interference with QDM writer |
| 3 | R004 qualified warehouse, exact candles, data provenance; R006 execution cost/sizing contracts | Isolated synthetic work yes; full real-data processing after qualification/appropriate resources | Exact parity and complete required inputs; conservative sizing and no unqualified assumptions promoted |
| 4 | I017 current execution/supervisor and I016 drift blockers, R005/R009/R010 | Yes, isolated offline branches; do not touch runtime | Explicit complete scenario/fault matrix, cross-store evidence/custody, persistent halt and reviewed integration; drift remains deny-only until independently qualified |
| 5 | R007/R008 baseline research and AT-M001–007 specifications/synthetic features; AT-P001/P002 adapter threat model and fake contract | Yes, synthetic/spec only until development admission and resource gates | Fixed research protocol and candidate budget, causal tests, no broker calls |
| 6 | R008/AT-M008/M009 and optional R011 ML experiments | After G0/G1 and signed protocol; use only qualified development data in separate reports | After-cost robust chronological evidence, comparable baselines, negative results retained; no edge is an acceptable conclusion |
| 7 | AT-P003–005 MT5-first/MT4 independently qualified read-only adapter and fault tests; P007/P008 product UX/security | Offline mock/spec yes now; actual terminal/demo read-only authorization and compatible host required | Independent account-bound read-only conformance and mock lifecycle safety; no production dispatch |
| 8 | R012/P006 separately authorized demo calibration and platform-specific recovery | Only after gates and human approval | Measured costs, protected fills, actual reconciliation and fault recovery; separate demo account |
| 9 | R013/M010/P009 independent final holdout and sustained shadow/demo | Only if independently sealed and separately authorized | Frozen candidate, predeclared uncertainty and risk gates. Inconclusive/failed -> remain halted |
| 10 | R014/P010 release eligibility, separately authorized canary protocol and post-canary review | No current live authorization | Independent review plus explicit user permission, legal/security review, per-account mandate, rollback/revocation; never automatically promote |

Parallel offline design is permitted only on isolated branches with synthetic fixtures: do not restart QDM or the research service, alter a running worktree, use a reserved dataset, change existing test baselines silently, connect to a broker, or merge stacked PRs just to clear a checklist. Separate data acquisition, research, runtime and release worktrees/roots. If a local command is mandatory, provide bounded instructions and its consequences; otherwise carry out GitHub engineering and validation without repetitive "next" prompts. Stop at a real safety/authorization blocker and report it exactly.

## 8. Living document maintenance and dated progress log

Update this file at the end of each engineering increment that changes the plan or evidence: date/time zone; ticket; exact commit/PR and base; changed paths; test command plus verified outcome (passed/skipped/failed and scope); data status without restricted payload; remaining blockers and single next action. Snapshot GitHub state rather than invent test results. Mark operator reports as operator evidence, distinguish CI from local host validation, and never mark a proposed control as released. Preserve historical entries and append corrections instead of rewriting past evidence. Keep PR draft until reviewed; no release authorization from this document. Link new tickets to the appropriate existing ID and update dependency order. All execution-related or research-candidate changes require separate approval where defined by existing governance.

| Date | Progress and evidence | Remaining |
|---|---|---|
| 2026-12-17 | Main foundation: QDM monthly pilot/acquisition, offline replay/warehouse, recovery and CI work documented; later main baseline includes AT-019C aggregation. Earlier operator pilot/research logs are exploratory, not certification. | Independent development qualification; measured costs/runtime proof |
| 2026-12-18 | Revised R001 roadmap and R002–R008 drafts plus integration checkpoint established. Operator reported 120 EURUSD monthly manifests and 97/23 count split. Intelligence and data-source roadmaps created separately. | Boundary protection, calendar qualification, full warehouse and candidate research |
| 2026-12-18–20 | Supplemental QDM and macro catalog/pilot/batch work; GBPUSD pilot UTC/export configuration corrected. Recurring QDM server reachability failures preserved staging. Draft #24 head 848d82b adds bounded exact-error retries under lock; both CI workflows verified green. | Final inventory, qualified source evidence; no license bypass |
| 2026-12-21 | Operator reported 30 local QDM tests passed, GBPUSD resumed and full Jul 2019–Dec 2024 subset published. Actual October 2024 export retry recovered without repeating successful update. USDJPY acquisition underway at last capture. | Confirm all 582 supplemental partitions including gold; do not infer current process state |
| 2026-12-21 | GitHub snapshot: 33 observed PRs, 32 open drafts; #1 merged; #13 and #14 are open issues. Latest #35 head f6f4227 has Offline tests and Warehouse integration successful. #32 Drift V2 computational check successful but documented no candidate selected. | Independent integration/regression closure, physical holdout and calendar gates, actual broker reconciliation |
| 2026-12-21 | Two Warrior Trading summaries reviewed; momentum-pullback research and explicit MT4/MT5 user-delegation product objective included in this documentation proposal. Existing code and protected tests unchanged. | Review this master plan, then R002/I004 #13 next; AT-M and AT-P workstreams proposed only |
| 2026-12-21 (WAT) | AT-R002/I004: [PR #37](https://github.com/nujoka1/nujoka-autotrader/pull/37), head `0b4d1491dd5379fd1d836c7c3a11463f6fe0dce2`, base `f6f4227`. [Evidence and paths](https://github.com/nujoka1/nujoka-autotrader/blob/0b4d1491dd5379fd1d836c7c3a11463f6fe0dce2/docs/partition-reader-admission.md): shared boundary, warehouse, candle store, calendar audit, new regression tests and documentation. Isolated subset: `python -B -m unittest discover -s tests -p 'test_*.py' -v` — 51 collected, 50 passed, one optional PyArrow skip; required CI not yet observed. No restricted payload/report access or change to local services, protected tests or thresholds. | Issue #13 remains open: independent host seal, TOCTOU/copies, scheduler/report admission, legacy unnamed replay and reviewed storage migration; source fingerprints change, do not rewrite existing receipts. |
| 2026-12-21 (WAT) | AT-R002/I004: PR #37 offline and warehouse workflows succeeded (runs 50830982194 and 50830982220). [PR #38](https://github.com/nujoka1/nujoka-autotrader/pull/38), head `849ff15a1881091385213cd7305299955c742bc6`, base `0b4d149`, adds [scheduler/path admission](https://github.com/nujoka1/nujoka-autotrader/blob/849ff15a1881091385213cd7305299955c742bc6/docs/scheduler-path-admission.md). Focused isolated `python -B -m unittest discover -s tests -p 'test_*.py' -q`: 67 collected, 66 passed, 1 PyArrow skip; first test run caught a report/month-key bug now corrected. Protected tests unchanged. Required PR #38 CI pending. | Standalone registry/aggregation readers, legacy unnamed replay, host seal, path races and migration remain open. No restricted data or services touched. |
| 2026-12-21 (WAT) | AT-R002/I004: PR #38 O/W passed (runs 50831853520 and 50831853471). [PR #39](https://github.com/nujoka1/nujoka-autotrader/pull/39), head `3fae857672ff6dbd24f168405e8092065664c291`, base `849ff15`, [standalone registry/aggregation admission evidence](https://github.com/nujoka1/nujoka-autotrader/blob/3fae857672ff6dbd24f168405e8092065664c291/docs/registry-reader-admission.md). Focused `python -B -m unittest discover -s tests -p 'test_*.py' -q`: 93 collected, 92 passed, 1 PyArrow skip; 11 new synthetic tests, protected tests unchanged; required PR #39 CI pending. | Alternate readers, legacy unnamed replay, independent custody, copied/mislabelled data, SQLite schema and path-race risks remain open. Canonical registry filename required; no schema change or legacy receipt rewrite. No actual restricted data or services touched. |
| 2026-12-21 (WAT) | AT-R002/I004: PR #39 O/W passed (runs 50832590967, 50832590976). [PR #40](https://github.com/nujoka1/nujoka-autotrader/pull/40), head `0be092d67860bbeba6550d1476e127ae09cc6c8b`, base `3fae857`, [legacy reader admission evidence](https://github.com/nujoka1/nujoka-autotrader/blob/0be092d67860bbeba6550d1476e127ae09cc6c8b/docs/legacy-reader-admission.md). Focused `python -B -m unittest discover -s tests -p 'test_*.py' -q`: 144 collected, 143 passed, 1 PyArrow skip; 11 new synthetic tests. Protected tests unchanged. Required PR #40 CI pending. | Legacy CLI usage intentionally stricter; unnamed direct CSV/replay compatibility and generic acquisition helpers remain outside full seal; range-level reader and output checks, independent custody, mount/copy/race risks open. No actual restricted data, network requests in tests or service changes. |
| 2026-12-21 (WAT) | AT-R002/I004: PR #40 O/W passed (runs 50833433890, 50833433847). [PR #41](https://github.com/nujoka1/nujoka-autotrader/pull/41), head `7f5b6089cf146058d897d266fa9fa1e3de8e1b69`, base `0be092d`, [whole-range/output admission evidence](https://github.com/nujoka1/nujoka-autotrader/blob/7f5b6089cf146058d897d266fa9fa1e3de8e1b69/docs/range-reader-admission.md). Focused `python -B -m unittest discover -s tests -p 'test_*.py' -q`: 156 collected, 155 passed, 1 PyArrow skip; 12 new synthetic tests; existing protected tests unchanged. Required PR #41 CI pending. | Consolidate boundary evidence, remaining alternate/unnamed APIs, reviewed host identity/storage migration, OS permissions and independent final seal; source fingerprints change. No restricted payload or running service access. |
| 2026-12-21 (WAT) | AT-R002/I004: PR #41 O/W passed (50834306295, 50834306393). [PR #42](https://github.com/nujoka1/nujoka-autotrader/pull/42), head `71b0742efdc93190b36ec85ddb5607a0a3c94444`, base `7f5b608`, [consolidated control evidence](https://github.com/nujoka1/nujoka-autotrader/blob/71b0742efdc93190b36ec85ddb5607a0a3c94444/docs/holdout-control-evidence.md) and [issue #13 update](https://github.com/nujoka1/nujoka-autotrader/issues/13#issuecomment-7917383197). Five code increments #37–#41 added 54 synthetic tests and passed both workflows; no protected test edits. Main API metadata: unprotected, required check enforcement off; rulesets visible empty, detailed protection GET 403. Docs-only commit, tests not run for this change. | R002 independent custody, branch enforcement, host/service migration and legacy API issues remain blocking. AT-R003 synthetic trial registration/lifecycle is next safe work; no research expansion. |
| 2026-12-21 (WAT) | AT-R003: [PR #43](https://github.com/nujoka1/nujoka-autotrader/pull/43), head `bb7f27f71abeaade7d0e78192a7d48bcc478215a`, base `71b0742`, [trial lifecycle evidence](https://github.com/nujoka1/nujoka-autotrader/blob/bb7f27f71abeaade7d0e78192a7d48bcc478215a/docs/trial-lifecycle-admission.md). Focused suite: 187 collected, 186 passed, one optional PyArrow skip; 18 new synthetic tests, protected tests unchanged. Versioned append-only lifecycle, strict admission and explicit pending inspection. PR #42 O/W passed (50835160848, 50835160761). PR #43 CI snapshot: Offline tests: completed / success (50836623741); Warehouse integration: completed / success (50836623661). | Rejects legacy stores without migration; cooperative SQLite guards, not independent custody. Supplied digests not verified against artifacts; actual research runners not integrated; independent signing and recovery procedure pending. Next: synthetic receipt/artifact binding. No actual data, broker or runtime access. |
| 2026-12-21 (WAT) | AT-R003: [PR #44](https://github.com/nujoka1/nujoka-autotrader/pull/44), head `0ce5ab9902a151790cf45ab562effa6ca445c9fa`, base `bb7f27f`, [content binding evidence](https://github.com/nujoka1/nujoka-autotrader/blob/0ce5ab9902a151790cf45ab562effa6ca445c9fa/docs/trial-content-binding.md). Focused suite: 206 collected, 205 passed, 1 optional PyArrow skip; 19 new synthetic tests, existing tests unchanged. Fixed candidate/config/protocol, named source fingerprints, interpreter, ordered synthetic input, fixed seed (no RNG), and exact published report bytes verified/replayed. PR #43 O/W passed (50836623741, 50836623661). PR #44 CI snapshot: Offline tests: in_progress (50837771955); Warehouse integration: in_progress (50837771868). | Declared Git SHA unverified; limited on-disk source manifest, not complete dependency/runtime attestation. Legacy receipt paths and actual runners remain unbound; independent signatures and reviewed recovery outstanding. No real data/use of restricted partitions, runtime or broker access. |

## Appendix A. GitHub evidence snapshot (pinned draft heads)

Source: GitHub pull request listing and pull-request-triggered workflow run queries as of 2026-12-21. This snapshot does not include the body of historical market reports. "O/W" means the observed Offline tests and Warehouse integration workflows succeeded at that exact commit, not that all business, safety, statistical, real-data or live gates passed. All open PRs below are drafts. A closed/merged PR is not a live promotion. Review full PR, actual test functions, CI jobs and scope when accepting each ticket.

| PR | Scope | Base | Pinned head | State and CI |
|---|---|---|---|---|
| [#1](https://github.com/nujoka1/nujoka-autotrader/pull/1) | Fix warehouse integration workflow YAML parsing | main | [a9d6025](https://github.com/nujoka1/nujoka-autotrader/commit/a9d6025ee7d30f3bdd9547d2c4e05b687351ac11) | Merged; O/W passed |
| [#2](https://github.com/nujoka1/nujoka-autotrader/pull/2) | DRAFT — AT-019C alternative review (do not merge duplicate) | main | [e23a627](https://github.com/nujoka1/nujoka-autotrader/commit/e23a62736003c7b0c1d6819d4b53a976d1e933db) | Draft, open; O/W passed |
| [#3](https://github.com/nujoka1/nujoka-autotrader/pull/3) | AT-R001: revised engineering roadmap and evidence baseline | main | [4206a39](https://github.com/nujoka1/nujoka-autotrader/commit/4206a3927e85d1d4e3e6a82b08d1766324c135af) | Draft, open; O/W passed |
| [#4](https://github.com/nujoka1/nujoka-autotrader/pull/4) | AT-R002: fail closed on reserved development dates | main | [7071b0a](https://github.com/nujoka1/nujoka-autotrader/commit/7071b0ac549299dbd5d21c481f2e1827eee79393) | Draft, open; O/W passed |
| [#5](https://github.com/nujoka1/nujoka-autotrader/pull/5) | AT-R003: offline trial preregistration foundation | main | [43da58d](https://github.com/nujoka1/nujoka-autotrader/commit/43da58de3ee0dd7e881fd4c42826297917777471) | Draft, open; O/W passed |
| [#6](https://github.com/nujoka1/nujoka-autotrader/pull/6) | AT-R004: protect calendar audit development boundary | main | [9cd1294](https://github.com/nujoka1/nujoka-autotrader/commit/9cd129423d2bc983d1afe5d77c85f904227f4044) | Draft, open; O/W passed |
| [#7](https://github.com/nujoka1/nujoka-autotrader/pull/7) | AT-R005: independent heartbeat policy foundation | main | [ad56e56](https://github.com/nujoka1/nujoka-autotrader/commit/ad56e56059e42e79afb798925ff6ac0855bb6b83) | Draft, open; O/W passed |
| [#8](https://github.com/nujoka1/nujoka-autotrader/pull/8) | AT-R006: explicit round-trip cost accounting | main | [520d495](https://github.com/nujoka1/nujoka-autotrader/commit/520d4957c055c49369ec30531d5525fe79156517) | Draft, open; O/W passed |
| [#9](https://github.com/nujoka1/nujoka-autotrader/pull/9) | AT-R007: winning-trade concentration diagnostics | main | [7e25af5](https://github.com/nujoka1/nujoka-autotrader/commit/7e25af53882d20d3a1a568fac330563228658eb2) | Draft, open; O/W passed |
| [#10](https://github.com/nujoka1/nujoka-autotrader/pull/10) | AT-R008: baseline hypothesis catalogue | main | [79327b9](https://github.com/nujoka1/nujoka-autotrader/commit/79327b9f3f475c7b85554aa1524db893e09e624b) | Draft, open; O/W passed |
| [#11](https://github.com/nujoka1/nujoka-autotrader/pull/11) | Integration checkpoint: AT-R002 through AT-R008 | main | [53ce18d](https://github.com/nujoka1/nujoka-autotrader/commit/53ce18def3a26ceca1bd921465746b9c1d059504) | Draft, open; O/W passed |
| [#12](https://github.com/nujoka1/nujoka-autotrader/pull/12) | AT-I001: Offline intelligence foundation, calendar abstention and alpha diagnostics | engineer/at-integration-r002-r008 | [934e78f](https://github.com/nujoka1/nujoka-autotrader/commit/934e78fa71f4dc85b6a212af51b475014ed08b68) | Draft, open; O/W passed |
| [#15](https://github.com/nujoka1/nujoka-autotrader/pull/15) | AT-FI-007: FRED CPI vintage acquisition pilot | engineer/at-fi-001-002 | [3f764f6](https://github.com/nujoka1/nujoka-autotrader/commit/3f764f6bb8937b35cb58ec5291baf1ccda187ba4) | Draft, open; O/W passed |
| [#16](https://github.com/nujoka1/nujoka-autotrader/pull/16) | AT-I003: Harden direct development replay and ML range admission (partial #13) | engineer/at-i001-intelligence-foundation | [2081969](https://github.com/nujoka1/nujoka-autotrader/commit/208196925ec923120572af1d510817ead58c3d96) | Draft, open; O/W passed |
| [#17](https://github.com/nujoka1/nujoka-autotrader/pull/17) | AT-I004: Independent holdout isolation qualification (synthetic canaries) | engineer/at-i003-replay-boundary | [746b0c5](https://github.com/nujoka1/nujoka-autotrader/commit/746b0c56749ecc41814db75aac9b38949ee964c3) | Draft, open; O/W passed |
| [#18](https://github.com/nujoka1/nujoka-autotrader/pull/18) | AT-I005: Reviewed point-in-time macro schedule qualification | engineer/at-i004-holdout-qualification | [2e0474d](https://github.com/nujoka1/nujoka-autotrader/commit/2e0474de4d3c9009285668da345fe01feabc8dfe) | Draft, open; O/W passed |
| [#19](https://github.com/nujoka1/nujoka-autotrader/pull/19) | AT-I006: Offline as-of macro abstention in synthetic tick replay | engineer/at-i005-macro-calendar-qualification | [ad8a12d](https://github.com/nujoka1/nujoka-autotrader/commit/ad8a12d927a15572be1757de23cd24d4820f8746) | Draft, open; O/W passed |
| [#20](https://github.com/nujoka1/nujoka-autotrader/pull/20) | AT-I007: Causal market session clock and synthetic attribution | engineer/at-i006-calendar-abstention-replay | [ebdcec2](https://github.com/nujoka1/nujoka-autotrader/commit/ebdcec23b1c90b246b685e4d3ef5cd3669739da5) | Draft, open; O/W passed |
| [#21](https://github.com/nujoka1/nujoka-autotrader/pull/21) | AT-I008: Causal offline volatility and quote-quality intelligence | engineer/at-i007-market-session-intelligence | [95ee543](https://github.com/nujoka1/nujoka-autotrader/commit/95ee5438435dc2fcc57167a7ad120828232f4e1f) | Draft, open; O/W passed |
| [#22](https://github.com/nujoka1/nujoka-autotrader/pull/22) | AT-D001: supplementary macro catalogue | engineer/at-fi-007-macro-pilot | [9478dc5](https://github.com/nujoka1/nujoka-autotrader/commit/9478dc56c53ada3f97ec0f18437a6fb4f12680fa) | Draft, open; O/W passed |
| [#23](https://github.com/nujoka1/nujoka-autotrader/pull/23) | AT-D002C/D: Qualification-only multi-series macro acquisition and resumable batch | engineer/at-d001-macro-catalogue | [00d2d74](https://github.com/nujoka1/nujoka-autotrader/commit/00d2d74785507253db54447edff73fec101f0949) | Draft, open; O/W passed |
| [#24](https://github.com/nujoka1/nujoka-autotrader/pull/24) | AT-D003: isolated QDM cross-market context acquisition | main | [848d82b](https://github.com/nujoka1/nujoka-autotrader/commit/848d82b9f92a0ead4f38b2872dd122e704f9e77f) | Draft, open; O/W passed |
| [#25](https://github.com/nujoka1/nujoka-autotrader/pull/25) | AT-I009: offline opportunity quality screening and ranking | engineer/at-i008-market-condition-intelligence | [382ab80](https://github.com/nujoka1/nujoka-autotrader/commit/382ab8025fe11072fc31e389fcc85a1a91808955) | Draft, open; O/W passed |
| [#26](https://github.com/nujoka1/nujoka-autotrader/pull/26) | AT-I010: causal offline decision intelligence | engineer/at-i009-opportunity-quality | [29a3680](https://github.com/nujoka1/nujoka-autotrader/commit/29a3680d99cb3ec89ac88facc67257f1d8cf23cd) | Draft, open; O/W passed |
| [#27](https://github.com/nujoka1/nujoka-autotrader/pull/27) | AT-I011: independent synthetic decision-to-risk admission | engineer/at-i010-decision-intelligence | [37c8a93](https://github.com/nujoka1/nujoka-autotrader/commit/37c8a932382537149f1d0765faa4839449fb9a7e) | Draft, open; O/W passed |
| [#28](https://github.com/nujoka1/nujoka-autotrader/pull/28) | AT-I012: synthetic execution lifecycle and recovery safety | engineer/at-i011-risk-admission | [14f465b](https://github.com/nujoka1/nujoka-autotrader/commit/14f465bfa06ba8bf5bb72cdd74ede03ff3547092) | Draft, open; O/W passed |
| [#29](https://github.com/nujoka1/nujoka-autotrader/pull/29) | AT-I013: independent offline runtime supervision and recovery diagnostics | engineer/at-i012-execution-safety | [6f895ad](https://github.com/nujoka1/nujoka-autotrader/commit/6f895ad3e7d5d85c9d20b5be6c93b026f5bc0d06) | Draft, open; O/W passed |
| [#30](https://github.com/nujoka1/nujoka-autotrader/pull/30) | AT-I014: offline equity and cost stand-down diagnostics | engineer/at-i013-runtime-supervision | [50a8ff8](https://github.com/nujoka1/nujoka-autotrader/commit/50a8ff8092a0b9244ed1689839c2e008f182aea4) | Draft, open; O/W passed |
| [#31](https://github.com/nujoka1/nujoka-autotrader/pull/31) | AT-I015: offline monitoring continuity and recovery | engineer/at-i014-stand-down | [c1cea04](https://github.com/nujoka1/nujoka-autotrader/commit/c1cea04fc0388a7e5171781be5ae5b57cdfcfb0e) | Draft, open; O/W passed |
| [#32](https://github.com/nujoka1/nujoka-autotrader/pull/32) | AT-I016: offline statistical drift research and halted journal | engineer/at-i015-monitoring-continuity | [02ae4ee](https://github.com/nujoka1/nujoka-autotrader/commit/02ae4ee51e5614a3b7e6c8c4cc9c3f7278247b04) | Draft, open; O/W passed; Drift V2 workflow passed (no selected candidate) |
| [#33](https://github.com/nujoka1/nujoka-autotrader/pull/33) | AT-I017: integrated offline acceptance and execution accounting | engineer/at-i016-statistical-drift | [15d1096](https://github.com/nujoka1/nujoka-autotrader/commit/15d10960403992babe47e8258d2275cfe0630da0) | Draft, open; O/W passed |
| [#34](https://github.com/nujoka1/nujoka-autotrader/pull/34) | AT-I017: retain unexpected closing fills and reverse exposure | engineer/at-i017-integrated-acceptance | [1f7f6a5](https://github.com/nujoka1/nujoka-autotrader/commit/1f7f6a5a4b325630049549a2c42e36f29809dd25) | Draft, open; O/W passed |
| [#35](https://github.com/nujoka1/nujoka-autotrader/pull/35) | AT-I017: post-execution reconciliation chronology and rejection recovery | engineer/at-i017-unexpected-close-accounting | [f6f4227](https://github.com/nujoka1/nujoka-autotrader/commit/f6f4227b9408c252aed656023f72c02fdc3b6c9d) | Draft, open; O/W passed |
| [#37](https://github.com/nujoka1/nujoka-autotrader/pull/37) | AT-R002/I004: direct reader admission hardening | engineer/at-i017-reconciliation-chronology | [0b4d149](https://github.com/nujoka1/nujoka-autotrader/commit/0b4d1491dd5379fd1d836c7c3a11463f6fe0dce2) | Draft, open; local 50 passed, one skipped; O/W passed (run IDs 50830982194, 50830982220) |
| [#38](https://github.com/nujoka1/nujoka-autotrader/pull/38) | AT-R002/I004: processing and scheduler admission | engineer/at-i004-reader-guard-hardening | [849ff15](https://github.com/nujoka1/nujoka-autotrader/commit/849ff15a1881091385213cd7305299955c742bc6) | Draft, open; local 66 passed, one skipped; O/W passed (runs 50831853520, 50831853471) |
| [#39](https://github.com/nujoka1/nujoka-autotrader/pull/39) | AT-R002/I004: standalone registry and aggregation admission | engineer/at-i004-scheduler-admission | [3fae857](https://github.com/nujoka1/nujoka-autotrader/commit/3fae857672ff6dbd24f168405e8092065664c291) | Draft, open; local 92 passed, one skipped; O/W passed (runs 50832590967, 50832590976) |
| [#40](https://github.com/nujoka1/nujoka-autotrader/pull/40) | AT-R002/I004: legacy smoke reader admission | engineer/at-i004-registry-reader-admission | [0be092d](https://github.com/nujoka1/nujoka-autotrader/commit/0be092d67860bbeba6550d1476e127ae09cc6c8b) | Draft, open; local 143 passed, one skipped; O/W passed (runs 50833433890, 50833433847) |
| [#41](https://github.com/nujoka1/nujoka-autotrader/pull/41) | AT-R002/I004: whole-range research and output admission | engineer/at-i004-legacy-reader-admission | [7f5b608](https://github.com/nujoka1/nujoka-autotrader/commit/7f5b6089cf146058d897d266fa9fa1e3de8e1b69) | Draft, open; local 155 passed, one skipped; O/W passed (runs 50834306295, 50834306393) |
| [#42](https://github.com/nujoka1/nujoka-autotrader/pull/42) | AT-R002/I004: consolidated control evidence | engineer/at-i004-range-reader-admission | [71b0742](https://github.com/nujoka1/nujoka-autotrader/commit/71b0742efdc93190b36ec85ddb5607a0a3c94444) | Draft, open; docs-only; O/W passed (runs 50835160848, 50835160761) |
| [#43](https://github.com/nujoka1/nujoka-autotrader/pull/43) | AT-R003: trial lifecycle admission | engineer/at-i004-control-evidence | [bb7f27f](https://github.com/nujoka1/nujoka-autotrader/commit/bb7f27f71abeaade7d0e78192a7d48bcc478215a) | Draft, open; local 186 pass / 1 skip; Offline tests: completed / success (50836623741); Warehouse integration: completed / success (50836623661) |
| [#44](https://github.com/nujoka1/nujoka-autotrader/pull/44) | AT-R003: synthetic content binding | engineer/at-r003-trial-lifecycle | [0ce5ab9](https://github.com/nujoka1/nujoka-autotrader/commit/0ce5ab9902a151790cf45ab562effa6ca445c9fa) | Draft, open; local 205 pass / 1 skip; Offline tests: in_progress (50837771955); Warehouse integration: in_progress (50837771868) |

## Appendix B. Main and separate legacy branch CI (push events)

| Branch | Pinned source | CI evidence | Interpretation |
|---|---|---|---|
| feat/at-019d-execution-stress | [d115b43](https://github.com/nujoka1/nujoka-autotrader/commit/d115b4380a6d72eaca7abc44dfc92b82ec9b2492) | O/W passed | Separate branch; review/integration not assumed |
| feat/at-019e-regime-attribution | [cedd02a](https://github.com/nujoka1/nujoka-autotrader/commit/cedd02af16ad60ac6c85de6b3e4950ae57820e2f) | O/W passed | Separate branch; review/integration not assumed |
| feat/at-019f-robustness | [c406a1a](https://github.com/nujoka1/nujoka-autotrader/commit/c406a1ae87ebcaab94c0d935ba3193d10b54ca4e) | O/W passed | Separate branch; review/integration not assumed |
| feat/at-019g-acceptance-screen | [bde994e](https://github.com/nujoka1/nujoka-autotrader/commit/bde994e9484d6803af32a7d0ded77ae4a698ab95) | O/W passed | Separate branch; review/integration not assumed |
| feat/at-020a-ml-walk-forward | [40f66c8](https://github.com/nujoka1/nujoka-autotrader/commit/40f66c8ed9f90999e8e70ee0948e46db6ec069c9) | O/W passed | Separate branch; review/integration not assumed |
| main | [488fe97](https://github.com/nujoka1/nujoka-autotrader/commit/488fe97a7ccf4783187e4c15704e6affb40af2c6) | O/W passed | Current canonical main snapshot, not current operator checkout |

## Appendix C. Source documents and open issues

- [Original AT-R001 roadmap and T-001–T-030 source crosswalk](https://github.com/nujoka1/nujoka-autotrader/blob/4206a3927e85d1d4e3e6a82b08d1766324c135af/docs/at-r001-revised-roadmap.md).
- [Intelligence roadmap](https://github.com/nujoka1/nujoka-autotrader/blob/f6f4227b9408c252aed656023f72c02fdc3b6c9d/docs/intelligence-roadmap.md).
- [Integrated acceptance](https://github.com/nujoka1/nujoka-autotrader/blob/f6f4227b9408c252aed656023f72c02fdc3b6c9d/docs/AT-I017-integrated-acceptance.md) and [latest chronology correction](https://github.com/nujoka1/nujoka-autotrader/blob/f6f4227b9408c252aed656023f72c02fdc3b6c9d/docs/AT-I017-reconciliation-chronology.md).
- [Supplemental QDM acquisition and retry behavior](https://github.com/nujoka1/nujoka-autotrader/blob/848d82b9f92a0ead4f38b2872dd122e704f9e77f/docs/at-d003-qdm-context.md).
- [Issue #13: development-only boundary](https://github.com/nujoka1/nujoka-autotrader/issues/13), open; critical independent qualification.
- [Issue #14: point-in-time macro calendar](https://github.com/nujoka1/nujoka-autotrader/issues/14), open; critical calendar source qualification.

**Documentation review checklist:** confirm scope, target platform priority, dependency ordering and current evidence statuses; independently verify host-only gaps; update this file without altering protected acceptance thresholds. No tests of market/runtime code were run for this documentation change, no broker was contacted and no existing services or datasets were altered.
