# AT-M006 — point-in-time news restriction for synthetic pullback execution

**Scope:** offline fixture integration only, no external calendar download,
actual release values, historical payload reads, broker connectivity, trading
authority or source-authentication claim. M005's `PullbackExecutionCase`
remains a deliberately calendar-unchecked synthetic control; the restricted
candidate path is `NewsGatedPullbackExecutionCase`, which requires an exact
immutable `CalendarTimeline`. An empty timeline is allowed as a negative
fixture, never as clearance. No callback or caller-provided "clear" flag is
accepted by the restricted case.

## Existing policy reused, not weakened

The existing I005/I006 calendar qualification, replay timeline and
`research_admission.assess_news` are used unchanged. The fixed EUR/USD
event-family catalog, exact source-wall-time/IANA conversion, normalized
artifact SHA256 binding, independent source/publisher/lineage and evidence
identities, approved coverage/rights, maximum 24-hour age and full inclusive
window coverage are checked by the existing qualifier. At each decision
clock select the latest reviewed artifact available at or before that clock
from each source. Never fall back to an earlier valid artifact after a newer
selected artifact fails. Do not parse future artifact payloads for this
decision. Both sources must agree on relevant events.

The inclusive restriction is **30 minutes before through 30 minutes after**
a scheduled high-impact event. Both exact boundaries block; only the
existing fixed catalog is represented. Missing, stale, malformed, conflicting,
shared-lineage, incomplete or future-only evidence is unverified and blocks
entry. Additional defense: a clear receipt must contain two distinct
artifact hashes and no relevant event IDs. The timeline's review records
are asserted fixture evidence, *not* authenticated custody or proof of
independent real sources.

## Entry lifecycle

1. When the selected M004 market/confirmation variant arms, evaluate the
   calendar at actual formation observation availability. This is not a
   retrospective bar-open time. If blocked/unverified, terminate the
   isolated news-gated case; later valid prices or reviews cannot resurrect
   it. Market-rejected formations need no calendar evaluation.
2. For the matching later selected price confirmation, require the stored
   clear formation receipt and matching setup identity, and evaluate the
   current as-of calendar again. A changed or invalid schedule blocks.
   Expired/invalidated/failed selected setups terminate without a fill.
   The M004 price detector itself remains a news-independent diagnostic;
   only the news-gated case may progress to a restricted pending entry.
   Full calendar evaluation is at formation and confirmation, not at every
   intervening armed quote.
3. Recheck valid pending observations (including observed quote events before
   latency and explicit clock advances) and again before the entry fill.
   Any blocked/unverified result is terminal, even if spread or latency
   would otherwise have prevented the fill. Existing expiry, invalidation
   and quote continuity gates can reject first on ineligible events; no
   bypass or retry. The unchanged market, account, risk and execution
   checks still apply after a clear calendar.
4. **No calendar check on existing exposure, protective stop/target, time,
   momentum, gap exit or post-close events.** Missing or changed news
   cannot delay an exit or fabricate liquidation. Existing quote-side,
   latency, slippage and open-exposure semantics are unchanged.

The M005 base has two internal entry-only hooks to support composition;
its synthetic control behavior and all prior tests remain unchanged.
The new report binds its execution and calendar policy identities and
retains formation setup/time/selected artifact hashes/event IDs, matching
confirmation evidence, latest pending receipt and number of pending
checks. This is bounded in-memory stage evidence, not a persistent
per-observation audit log, original review receipt store or signed trial
authorization. `news_checked` means a formation evaluation occurred;
it does not mean the calendar was clear. All reports remain non-authorizing.

## Synthetic acceptance evidence

`tests/test_pullback_news.py`: clear-stage and ungated trade parity;
long/short inclusive boundary and outside controls; future-only/missing
source, disagreement, stale/incomplete coverage, shared lineage, rights,
hash mismatch; exact as-of selection of corrupt and valid revised
artifacts; pending crossing before latency and explicit clock advance;
malformed decision evidence; selected setup cancellation; reserved clock
rejection before calendar evaluation; stop/target/time/M5 exit tests
with a calendar method that raises if consulted after entry. No previous
test changed. No actual calendar or historical price series accessed.

## Outstanding

The current I002/I005 source evidence, historical as-of schedule
acquisition, rights/independent timestamp verification, actual event
coverage, unscheduled news, authenticated trusted receipt custody and
large-scale assessment performance remain unqualified. No backtested
profitability, production fitness or broker stop guarantee. M008 should
use the gated candidate path (not the unchecked synthetic control) and
register the fixed family before any qualified development evaluation.
M007 follows: persist explicit consecutive-loss count/reset policy in
synthetic lifecycle with restart and reconciliation tests.
