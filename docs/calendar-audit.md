# AT-018G historical completeness diagnostic

Read-only monthly audit compares every Parquet row to the original QDM CSV in order, validates hashes, counts, precision, UTC range, same-timestamp counts, gap lengths and spread statistics. Reports missing minutes, separating Saturday core gaps from other dates as a deliberately conservative heuristic. No inferred closure is certified, no missing quotes are fabricated. Sunday/Friday boundaries, holidays, DST and quiet periods remain unresolved until source-specific session evidence is acquired. CSV-to-Parquet parity does not prove vendor coverage. Source count and timezone evidence per month still required. Reports exclusively published, source untouched. Additional full row comparison has unmeasured runtime. Four synthetic classification tests pending CI; actual row-level audit remains unverified.

Run after processing: python -m autotrader.calendar_audit --start 2016-12-01 --end 2017-01-01 --output reports/calendar-v1

Continuous monitoring, safe stale-lock recovery, systemd supervision and failure injection remain explicit subsequent requirements. No QDM acquisition changes.
