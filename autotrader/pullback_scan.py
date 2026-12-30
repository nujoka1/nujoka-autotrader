"""Bounded synthetic intraday stream. No external feed or file arguments."""
from dataclasses import replace
from datetime import date, datetime, timezone

from .calendar_replay import CalendarTimeline
from .market_conditions import POLICY, TimedQuote
from .momentum_pullback import CompletedMid, MINUTE_MS, completed_m1
from .pullback_research_tapes import calendar, generate
from .pullback_runtime import _indices
from .pullback_series import _partition
from .pullback_warehouse import MAX_ROWS, Replay, _fixture_ticks, _validate_candles
from .research_replay import millis

PROTOCOL = "generated_intraday_v1"
MODES = ("regular", "gap", "silence")
DAY = date(2021, 2, 2)
PATTERNS = (3, 0, 1, 3)


def _events(ticks):
    start = previous = None
    bucket = []
    for t in ticks:
        if previous is not None and t.ms <= previous:
            raise ValueError("ambiguous scan quote clock")
        previous = t.ms
        minute = t.ms // MINUTE_MS * MINUTE_MS
        yield TimedQuote(t.ms, t.ms, t.ms, t.bid, t.ask)
        if bucket and minute != start:
            yield completed_m1(start, t.ms, bucket)
            bucket.clear()
        start = minute
        bucket.append(t)


def replay(mode, scenario):
    if type(mode) is not str or mode not in MODES:
        raise ValueError("registered intraday fixture required")
    ticks, calendars = [], []
    for i, source in enumerate(PATTERNS):
        sc, cfg = _indices(source, scenario)
        base = generate(sc, cfg)
        start = millis(datetime(2021, 2, 2, 9+i, tzinfo=timezone.utc))
        shift = start - base.start_ms
        calendars.append(calendar(base.formation_ms + shift, sc.news))
        # One initial warm-up. Retain every subsequent intervening minute.
        block = [replace(t, ms=t.ms + shift) for t in _fixture_ticks(base, cfg)
                 if not i or t.ms >= base.start_ms]
        if ticks:
            minute = (ticks[-1].ms // MINUTE_MS + 1) * MINUTE_MS
            while minute < start:
                ticks.extend(replace(block[0], ms=minute+dt) for dt in (0, 20000, 40000))
                minute += MINUTE_MS
        if i == 2 and mode != "regular":
            # Stop publishing quotes after entry. Never fill from a silent clock.
            ticks.extend(block[:-8])
            if mode == "gap":
                ticks.extend(replace(t, ms=t.ms+120000) for t in block[-8:])
            break
        ticks.extend(block)
    if not 0 < len(ticks) <= MAX_ROWS:
        raise ValueError("scan row bound")
    rows, decoded, binding = _partition(tuple(ticks), DAY.replace(day=1))
    events = tuple(_events(decoded))
    count = _validate_candles(rows, events)
    timeline = CalendarTimeline(tuple(c.first[0] for c in calendars),
                                tuple(c.second[0] for c in calendars))
    return Replay(timeline, events, dict(protocol=PROTOCOL, mode=mode, partition=binding,
                  completed_m1=count, synthetic_only=True, research_accepted=False,
                  timezone_qualified=False, calendar_reconciled=False))


def restore_detector(case, events, cursor):
    """Rebuild only market observations. Never replay a prior execution."""
    if type(cursor) is not int or not 0 <= cursor < len(events):
        raise ValueError("invalid scan cursor")
    for e in events[:cursor]:
        if type(e) is CompletedMid:
            case._engine.update_m1(e, asof_ms=e.available_ms)
        else:
            case._engine.update_quote(e)
            case._last_quote = e


def check_silence(case, quote):
    if case._position is None:
        return None
    last = case._last_quote.available_ms
    deadline = last + POLICY.max_quote_age_ms + 1
    if quote.available_ms <= deadline:
        return None
    pending = case.advance(deadline)
    if pending.status != "exit_pending" or pending.position is None or pending.trade is not None:
        raise ValueError("unresolved quote discontinuity")
    return dict(last_ms=last, requested_ms=deadline, resumed_ms=quote.available_ms)
