"""Read-only market data boundary. No credentials, network or order methods."""
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Protocol, Iterable
from .paper import Quote

@dataclass(frozen=True)
class SpotSnapshot:
    """Normalized complete spot snapshot; prices are integer 1e-5 units."""
    symbol_id: int
    timestamp_ms: int
    bid: int
    ask: int

class ReadOnlySource(Protocol):
    def snapshots(self) -> Iterable[SpotSnapshot]: ...

def normalize(snapshot: SpotSnapshot, expected_symbol_id: int) -> Quote:
    if not isinstance(snapshot, SpotSnapshot):
        raise TypeError("SpotSnapshot required")
    fields = (snapshot.symbol_id, snapshot.timestamp_ms, snapshot.bid, snapshot.ask, expected_symbol_id)
    if any(type(x) is not int or x <= 0 for x in fields):
        raise ValueError("positive integer fields required")
    if snapshot.symbol_id != expected_symbol_id:
        raise ValueError("unexpected symbol")
    try:
        timestamp = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=snapshot.timestamp_ms)
    except OverflowError as exc:
        raise ValueError("timestamp out of range") from exc
    return Quote(timestamp, Decimal(snapshot.bid)/100000, Decimal(snapshot.ask)/100000)

def read_quotes(source: ReadOnlySource, symbol_id: int, *, limit: int = 1000):
    """Bounded iterator for complete snapshots, strict chronological order."""
    if type(limit) is not int or not 1 <= limit <= 100000:
        raise ValueError("invalid limit")
    if type(symbol_id) is not int or symbol_id <= 0:
        raise ValueError("invalid symbol")
    from itertools import islice
    previous = None
    for snapshot in islice(source.snapshots(), limit):
        quote = normalize(snapshot, symbol_id)
        if previous is not None and quote.time <= previous:
            raise ValueError("nonincreasing quote timestamp")
        previous = quote.time
        yield quote
