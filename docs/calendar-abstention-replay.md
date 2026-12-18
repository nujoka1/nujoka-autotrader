# AT-I006 — Offline macroeconomic abstention integration

Draft, synthetic-only. Depends on PR #18 (AT-I005) and earlier research and
holdout drafts. Issue #14 remains open. No provider, dataset, broker, service,
or live runtime was accessed. Existing protected tests are unchanged.

## Experimental execution path

The deterministic one-position tick state machine gains an optional entry
observation hook, shared by its existing replay implementation, rather than a
second fill simulator. Existing calls without a hook preserve the original
result schema, cost model, entry and exit semantics. A gated multi-candidate
experiment requires an explicit hook for every candidate; the hook accepts
only typed offline observations, not boolean or order-producing callbacks.

`calendar_replay.CalendarTimeline` indexes two immutable, chronological
reviewed source streams by independent historical availability timestamps.
Indexing considers availability metadata, not future schedule payloads.
At each simulated timestamp, use only the latest version whose availability is
at or before that time, then qualify its exact normalized artifact and compare
the two sources. If either version is absent, invalid, stale, or conflicting,
the result is unverified. Never fall back to an earlier version to hide an
invalid newer one. Duplicate availability times and a changed identity within
a source stream are rejected at construction. These are not authenticated
provider or review-store records. No future artifact payload enters an earlier
decision.

`tick_execution._machine` with an explicit entry hook:

1. When flat, assess new signals at the original signal-availability timestamp
   (not the later quote time). Only a clear observation admits a pending simulated
   entry. Blocked/unverified signals are rejected and never queued for later.
2. On every observed quote while pending and not expired, re-assess at quote
   time, even if latency or spread prevents a fill. Blocked/unverified evidence
   cancels the pending intent, with no automatic requeue.
3. A clear result alone cannot produce a fill: original quote timing, latency,
   expiry and spread conditions still apply.
4. Existing positions and triggered stop/target exits never consult the
   calendar entry hook. The original side-specific prices, slippage, commission
   and marked-PnL logic are unchanged. This does not provide broker-side
   protection or an independent wall-clock timer.
5. Record signal admissions, macro rejections, cancellations and entry
   admissions with decision timestamp, original intent timestamp, status,
   reason, selected normalized artifact hash references and event IDs. Existing
   busy, expired and future-signal counters retain their semantics.

This is an experimental simulation only. `replay_fixture` requires an explicit
development-only month range and bounds every supplied synthetic tick/intent.
It has no file reader or CLI. It returns the proposed policy identity, date
bounds, costs and result with synthetic_only true, research_accepted false,
trading_authorized false. Its API does not prove supplied data are synthetic;
use only synthetic fixtures in this draft. A generic callback is not a risk
gate and must never be wired to a broker or runtime authorization.

## Verification

New fixture tests verify missing/conflicting calendar abstention, exact as-of
selection, no invalid-newer fallback, future version exclusion, invalid
metadata and clocks, pending cancellation on a restriction boundary (also when
spreads prevent a fill), stop/target parity while news is blocked, short-stop
parity when calendar becomes unverified, exits never consulting the entry hook,
clear-calendar exact baseline parity, expiry semantics, audit details and
development range rejection before any iteration. Existing simulation tests
and warehouse fixture tests remain in CI.

The calendar's 30-minute inclusive window and 24-hour maximum schedule age
remain proposed research assumptions, not verified optimal parameters.
The policy identity binds those constants and catalog, not a complete trial
receipt. Audit records are kept in-memory for bounded synthetic fixtures;
whole-history use needs measured performance and streamed/persistent audit
publication. No expected profitability, release coverage, or real source
availability is established.

## Required before historical use

Qualify actual development-only source archives, external review receipts,
source completeness, rights, and timestamp evidence; isolate holdout access;
bind timeline manifests, source review digests, code, costs, exact policy and
trial ID before research; integrate a separate reviewed warehouse runner (do
not silently modify the existing monthly report protocol); compare identical
market windows/costs against the ungated baseline with documented missingness,
abstentions and failure cases. Existing capital replay, shadow runtime and
live paths are intentionally not connected. Do not merge or enable automatically.
