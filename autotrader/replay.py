"""Deterministic, offline bar replay. Signals are observations, not orders."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Iterable

@dataclass(frozen=True)
class Bar:
    time: datetime
    close: Decimal

    def __post_init__(self):
        if self.time.tzinfo is None or self.time.utcoffset() is None:
            raise ValueError("timezone required")
        if not isinstance(self.close, Decimal) or not self.close.is_finite() or self.close <= 0:
            raise ValueError("positive finite Decimal close required")

@dataclass(frozen=True)
class Observation:
    time: datetime
    close: Decimal
    direction: int

def replay(bars: Iterable[Bar], fast: int = 3, slow: int = 5) -> tuple[Observation, ...]:
    """Trailing moving-average baseline; no fills or future data."""
    if type(fast) is not int or type(slow) is not int or not 1 <= fast < slow <= 10000:
        raise ValueError("invalid windows")
    from collections import deque
    window = deque(maxlen=slow)
    previous = None
    result = []
    for bar in bars:
        if not isinstance(bar, Bar):
            raise TypeError("Bar required")
        time = bar.time.astimezone(timezone.utc)
        if previous is not None and time <= previous:
            raise ValueError("timestamps must be strictly increasing")
        previous = time
        window.append(bar.close)
        direction = 0
        if len(window) == slow:
            values = tuple(window)
            a = sum(values[-fast:]) * slow
            b = sum(values) * fast
            direction = int(a > b) - int(a < b)
        result.append(Observation(time, bar.close, direction))
    return tuple(result)
