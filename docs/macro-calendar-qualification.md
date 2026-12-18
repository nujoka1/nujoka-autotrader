# AT-I005 — Historical macro schedule qualification

Draft, qualification only. Depends on the intelligence and holdout drafts;
related to AT-I002 / issue #14 and the independent FRED pilot in PR #15.
No external provider was contacted, no real market or calendar rows were read,
and no historical simulation was run.

## Different evidence types

PR #15's `macro_acquisition.collect` produces a CPIAUCSL staging artifact with
date-precision vintage intervals and null publication/availability timestamps.
It marks intraday eligibility and research acceptance false. The artifact is
not a historical economic event schedule. Do not infer an event at midnight,
infer availability from a reference month or vintage day, or use the latest
revised value as an originally available feature.

Use independent, historically attributable schedule evidence for calendar
abstention; qualify numeric observations separately with verified publication
and availability times, units, revisions, and rights before any feature join.
A modern retrospective calendar is not necessarily an as-of schedule.

## Proposed event scope for the initial EUR/USD research protocol

These are hypotheses and candidate primary publishers, not verified available
historical datasets or calibrated risk classifications.

| Fixed family | Currency | Candidate primary publisher |
| --- | --- | --- |
| usd-payrolls | USD | US Bureau of Labor Statistics |
| usd-cpi | USD | US Bureau of Labor Statistics |
| usd-policy-decision | USD | Federal Reserve |
| usd-gdp | USD | US Bureau of Economic Analysis |
| eur-employment | EUR | Eurostat |
| eur-inflation | EUR | Eurostat |
| eur-policy-decision | EUR | European Central Bank |
| eur-gdp | EUR | Eurostat |

Every family above is provisionally designated high impact, not optimized.
Coverage is only the fixed catalog, not all macro risks. Other relevant event
types, speeches, unscheduled news, market holidays, underlying release delays
and after-release liquidity remain separate research questions. Do not broaden
the catalog retrospectively to improve a backtest. Preregister changes.

## Evidence and trust boundary

`calendar_qualification.SourceReview` is an out-of-band trusted-custodian
record. Never read it from a provider payload or use an LLM to approve it.
For each normalized artifact, a reviewer must independently verify publisher
ownership, archive identity, original-document integrity, historic as-of
availability evidence, exact source timezone, event ID mapping, complete
coverage of the fixed family catalog over the declared interval, and rights to
use the material. Store the original document, timestamp evidence, rights
evidence and review receipt independently, and bind their SHA-256 references.

The normalized artifact checksum is computed and compared against that
separately held review record, which also binds the verified second-precision
availability timestamp. The code does not authenticate the reviewer, fetch or
rehash the original documents or prove the coverage assertion. Those are
custodian and independent-review obligations. A trusted receipt store or signed
promotion is still required. Different IDs and digests do not by themselves
prove independent provenance. A second archive must be independently recorded,
not merely a renamed mirror of the first source; separately verify lineage.
Do not introduce a synthetic review record into the actual research warehouse.

## Normalized input protocol

Canonical UTF-8 JSON (sorted keys, compact separators, no trailing newline):

- `protocol`: macro_schedule_qualification_v1
- `source_id`: stable reviewed source ID
- `available_utc`: independently verified historical availability at UTC
  second precision (never round earlier than independently proven availability)
- `coverage_start_utc`, `coverage_end_utc`: inclusive UTC second bounds
- `covered_families`: exact sorted fixed catalog
- `events`: list of records with only event_id (family:stable-reference),
  family, currency, wall_time (source-local second precision), source_timezone
  (IANA), and scheduled_utc (verified UTC second precision).

The source data must be prepared and qualified within the development interval.
Do not load restricted data into this API or inspect 2025+ content to choose
thresholds. Normalized time strings must be exact ISO UTC Z seconds, and local
wall times must independently convert to the stated UTC time. Reject ambiguous
or nonexistent DST times, date-only timestamps, unknown event families,
duplicates, noncanonical or tampered bytes, unexpected fields including actual,
forecast, revised values and provider-selected impact. The parser has a 2 MiB
artifact and 2,000-event limit; both are engineering bounds.

The wrapper validates publisher/lineage and artifact/evidence distinctions,
historical availability at or before the simulated decision, maximum schedule
age of 24 hours, coverage of the inclusive ±30-minute decision window, and
independent agreement using the existing `research_admission.assess_news`.
A future schedule revision must never be substituted for the earlier snapshot.
The age and window remain proposed research assumptions, not fitted results.

Outputs are calendar observations: blocked, unverified, or clear for the fixed
tracked catalog. All retain trading_authorized false. Clear is NOT approval
of a strategy, research result or trade. Missing, disagreement and unverified
evidence must abstain from new-entry eligibility when later wired into replay;
protective exits and position handling must remain independent.

## Validation and pending integration

`tests/test_calendar_qualification.py`: synthetic reviewed artifacts, exact
digest bind, source independence assertions, future/late/stale snapshot denial,
date-only rejection, timestamp/DST and coverage checks, unknown and duplicate
events, unexpected observation values, canonicalization, restricted
boundary and two-source agreement. No fixture represents an actual release.

Next: establish actual development-only source archives and timestamp/rights
evidence, independently review their completeness and normalize them under this
contract; retain revisions as immutable point-in-time snapshots. Integration
must select only the latest available qualifying snapshot per source at each
simulated decision, report abstention counts/reasons, preserve existing exit
paths and register the policy/artifact hashes before the trial. No backtest
or runtime wiring is included here. Issue #14 remains open; actual provider
qualification and an authenticated FRED smoke test are unverified.
