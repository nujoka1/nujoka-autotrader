"""Fixed synthetic multi-session Parquet replay. No disk market reader."""
from dataclasses import replace
from datetime import date, datetime, timezone
from itertools import groupby

from .development_boundary import development_month
from .market_conditions import TimedQuote
from .momentum_pullback import MINUTE_MS, completed_m1
from .paper_release_policy import identity
from .pullback_research_tapes import calendar, generate
from .pullback_runtime import _indices
from .pullback_warehouse import MAX_ROWS, Replay, _fixture_ticks, _roundtrip, _validate_candles
from .research_replay import millis
from .tick_execution import Tick

PROTOCOL = "generated_pullback_series_v1"
# Original scene index, synthetic session date. Every window begins flat.
SCHEDULE = ((2, "2021-01-29"), (0, "2021-02-02"), (1, "2021-02-03"), (3, "2021-02-04"))


def _clock(ticks, warmup):
    """Count all prints. Identical simultaneous quotes have one executable clock."""
    bucket = []
    events, gaps = [], []
    start = previous = None
    repeats = 0
    for ms, group in groupby(ticks, key=lambda row: row.ms):
        rows = tuple(group)
        tick = rows[0]
        if type(tick) is not Tick or any(row != tick for row in rows):
            raise ValueError("conflicting simultaneous quotes")
        if previous is not None and ms <= previous:
            raise ValueError("reversed quote time")
        previous = ms
        minute = ms // MINUTE_MS * MINUTE_MS
        repeats += len(rows) - 1
        if bucket and minute > start + MINUTE_MS:
            if minute > warmup:
                raise ValueError("gap inside active fixture window")
            # Only the flat prelude may be interrupted. Discard the unconfirmed
            # bucket and its entire context. No future quote can fill this gap.
            gaps.append([start + MINUTE_MS, minute])
            bucket.clear()
            events.clear()
        events.append(TimedQuote(ms, ms, ms, tick.bid, tick.ask))
        if bucket and start != minute:
            events.append(completed_m1(start, ms, bucket))
            bucket.clear()
        start = minute
        bucket.extend(rows)
    if not events or events[0].available_ms != warmup:
        raise ValueError("missing fresh warm-up")
    return tuple(events), gaps, repeats


def _partition(ticks, month):
    first, last = development_month(month)
    rows, digest, version = _roundtrip(ticks, first, last)
    decoded = tuple(Tick(millis(t), b, a) for t, b, a, _ in rows)
    if decoded != ticks or any(v != 1 for _, _, _, v in rows):
        raise ValueError("changed series rows")
    evidence = dict(month=month.strftime("%Y-%m"), rows=len(rows),
                    parquet_sha256=digest, pyarrow=version)
    return rows, decoded, evidence


def replay(index, scenario):
    _indices(index, scenario)
    if index >= len(SCHEDULE):
        raise ValueError("series exhausted")
    source, day = SCHEDULE[index]
    sc, cfg = _indices(source, scenario)
    month, _ = development_month(date.fromisoformat(day).replace(day=1))
    base = generate(sc, cfg)
    offset = (date.fromisoformat(day) - date.fromisoformat(sc.day)).days * 86400000
    ticks = tuple(replace(t, ms=t.ms + offset) for t in _fixture_ticks(base, cfg))
    # A duplicate during warm-up, never a second fill opportunity.
    ticks = (ticks[0],) + ticks
    warmup = ticks[0].ms
    parts = []
    if index == 1:
        # Friday after the previous close. A missing minute and weekend-sized
        # discontinuity precede Monday's fresh warm-up. No closure is inferred.
        friday = millis(datetime(2021, 1, 29, 20, tzinfo=timezone.utc))
        prefix = tuple(Tick(friday + i * MINUTE_MS, 110000, 110003) for i in (0, 1, 3))
        parts.append((prefix, date(2021, 1, 1)))
    parts.append((ticks, month))
    if sum(len(block) for block, _ in parts) > MAX_ROWS:
        raise ValueError("series row bound")
    decoded, bindings = [], []
    for block, first in parts:
        rows, batch, binding = _partition(block, first)
        decoded.extend(batch)
        bindings.append(binding)
    events, gaps, repeats = _clock(decoded, warmup)
    count = _validate_candles(rows, events)
    evidence = dict(protocol=PROTOCOL, schedule_sha256=identity(SCHEDULE), session=day,
                    partitions=bindings, missing_intervals=gaps, duplicate_prints=repeats,
                    completed_m1=count, synthetic_only=True, research_accepted=False,
                    timezone_qualified=False, calendar_reconciled=False)
    return Replay(calendar(base.formation_ms + offset, sc.news), events, evidence)
