"""Offline partial quote assembly for read-only feed adapters."""
from dataclasses import dataclass
from .market_data import SpotSnapshot, normalize

@dataclass(frozen=True)
class PartialQuote:
    symbol_id: int
    timestamp_ms: int
    bid: int | None = None
    ask: int | None = None

class QuoteState:
    def __init__(self, symbol_id: int, max_age_ms: int = 2000):
        if type(symbol_id) is not int or symbol_id <= 0 or type(max_age_ms) is not int or max_age_ms <= 0:
            raise ValueError("invalid configuration")
        self.symbol_id = symbol_id
        self.max_age_ms = max_age_ms
        self.reset()

    def reset(self):
        self.bid = self.ask = None
        self.last = None

    def update(self, event: PartialQuote):
        if not isinstance(event, PartialQuote) or event.symbol_id != self.symbol_id:
            raise ValueError("unexpected event or symbol")
        t = event.timestamp_ms
        if type(t) is not int or t <= 0 or (self.last is not None and t < self.last):
            raise ValueError("invalid event time")
        if event.bid is None and event.ask is None:
            raise ValueError("empty update")
        for value in (event.bid, event.ask):
            if value is not None and (type(value) is not int or value <= 0):
                raise ValueError("invalid price")
        self.last = t
        if event.bid is not None:
            self.bid = (event.bid, t)
        if event.ask is not None:
            self.ask = (event.ask, t)
        if self.bid is None or self.ask is None:
            return None
        if t - min(self.bid[1], self.ask[1]) > self.max_age_ms:
            return None
        snapshot = SpotSnapshot(self.symbol_id,t,self.bid[0],self.ask[0])
        try:
            return normalize(snapshot,self.symbol_id)
        except ValueError:
            self.reset()
            raise
