"""Generated-only Parquet replay for the primary pullback case. No input paths."""
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256

from .calendar_replay import CalendarTimeline
from .candle_store import derive_fast
from .development_boundary import development_month
from .market_conditions import TimedQuote
from .momentum_pullback import CompletedMid, MINUTE_MS, completed_m1
from .paper_release_policy import identity
from .pullback_research_tapes import generate
from .pullback_runtime import _indices
from .research_replay import millis
from .tick_execution import Tick
from .warehouse import iter_parquet_rows, parquet_schema

PROTOCOL = "generated_pullback_warehouse_v1"
MAX_ROWS = 20_000


@dataclass(frozen=True)
class Replay:
    timeline: CalendarTimeline
    events: tuple[CompletedMid | TimedQuote, ...]
    evidence: dict

    @property
    def sha256(self):
        versions = [[(sha256(v.artifact).hexdigest(), asdict(v.review)) for v in stream]
                    for stream in (self.timeline.first, self.timeline.second)]
        return identity(dict(evidence=self.evidence, calendar=versions, events=[
            (type(e).__name__, asdict(e)) for e in self.events]))


def _fixture_ticks(tape, cfg):
    """Author synthetic ticks. The engine will see only their decoded values."""
    def price(ms, mid):
        spread = 2 + mid % 2 + cfg.extra_quote_spread_points
        return Tick(ms, (mid - spread) // 2, (mid + spread) // 2)

    for bar in tape.events:
        if type(bar) is not CompletedMid or bar.open_ms >= tape.formation_ms:
            continue
        # Generate the warm-up from extrema, without copying bars into replay.
        other = bar.high_x2 if bar.open_x2 == bar.low_x2 else bar.low_x2
        yield price(bar.open_ms, bar.open_x2)
        yield price(bar.open_ms + 20_000, other)
        yield price(bar.open_ms + 40_000, bar.close_x2)
    # The existing quote script spans the last second of formation onward.
    # Give the confirmation minute its own closing print before the boundary.
    close = next(e for e in tape.events if type(e) is CompletedMid
                 and e.open_ms == tape.formation_ms)
    for event in tape.events:
        if type(event) is TimedQuote:
            if event.available_ms == close.close_ms:
                yield price(close.close_ms - 3, close.low_x2)
                yield price(close.close_ms - 2, close.high_x2)
                yield price(close.close_ms - 1, close.close_x2)
            yield Tick(event.available_ms, event.bid_points, event.ask_points)


def _events(ticks):
    """A quote arriving in a new minute makes the preceding bar observable."""
    bucket = []
    start = previous = None
    for tick in ticks:
        if type(tick) is not Tick or (previous is not None and tick.ms <= previous):
            raise ValueError("ambiguous or reversed quote clock")
        previous = tick.ms
        minute = tick.ms // MINUTE_MS * MINUTE_MS
        if bucket and minute > start + MINUTE_MS:
            raise ValueError("missing fixture minute")
        yield TimedQuote(tick.ms, tick.ms, tick.ms, tick.bid, tick.ask)
        if bucket and minute != start:
            yield completed_m1(start, tick.ms, bucket)
            bucket = []
        start = minute
        bucket.append(tick)
    # No closing observation for the last bucket, even at end of input.


def _roundtrip(ticks, first, last):
    import pyarrow as pa
    import pyarrow.parquet as pq

    columns = ([t.ms for t in ticks], [t.bid for t in ticks], [t.ask for t in ticks],
               [1] * len(ticks))
    table = pa.Table.from_arrays(columns, schema=parquet_schema())
    sink = pa.BufferOutputStream()
    pq.write_table(table, sink, compression="NONE", row_group_size=512)
    data = sink.getvalue()
    with pq.ParquetFile(pa.BufferReader(data)) as source:
        rows = tuple(iter_parquet_rows(source, first, last, len(ticks)))
    return rows, sha256(data).hexdigest(), pa.__version__


def _validate_candles(rows, events):
    expected = []

    def emit(key, bar):
        if key == (1, "mid"):
            expected.append(tuple(bar))

    count, _ = derive_fast(((t, bid, ask) for t, bid, ask, _ in rows), emit)
    closed = [(e.open_ms // MINUTE_MS, e.open_x2, e.high_x2, e.low_x2, e.close_x2,
               e.tick_count) for e in events if type(e) is CompletedMid]
    # Candle storage flushes its final bucket. Replay must leave it unconfirmed.
    if count != len(rows) or not closed or closed != expected[:-1]:
        raise ValueError("warehouse M1 reconciliation failed")
    return len(closed)


def generate_replay(scene, scenario):
    """Only registered integer indices. No file, byte, or data-provider argument."""
    sc, cfg = _indices(scene, scenario)
    first, last = development_month(date.fromisoformat(sc.day).replace(day=1))
    tape = generate(sc, cfg)
    ticks = tuple(_fixture_ticks(tape, cfg))
    if not 0 < len(ticks) <= MAX_ROWS:
        raise ValueError("fixture row count out of bounds")
    rows, digest, version = _roundtrip(ticks, first, last)
    decoded = tuple(Tick(millis(t), b, a) for t, b, a, _ in rows)
    if decoded != ticks or any(v != 1 for _, _, _, v in rows):
        raise ValueError("warehouse row round trip mismatch")
    events = tuple(_events(decoded))
    count = _validate_candles(rows, events)
    evidence = dict(protocol=PROTOCOL, original_tape_sha256=tape.sha256,
                    parquet_sha256=digest, pyarrow=version, month=first.strftime("%Y-%m"),
                    ticks=len(rows), completed_m1=count, synthetic_only=True,
                    research_accepted=False, timezone_qualified=False, calendar_reconciled=False)
    return Replay(tape.timeline, events, evidence)
