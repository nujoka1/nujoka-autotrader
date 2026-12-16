"""Causal directional research baselines, without execution."""
from collections import deque
from decimal import Decimal
from datetime import timezone
from .replay import Bar, Observation

NAMES = ("trend", "breakout", "reversion")

def signals(bars, name, window=20, threshold=Decimal("0.01")):
    if name not in NAMES:
        raise ValueError("unknown strategy")
    if type(window) is not int or not 2 <= window <= 10000:
        raise ValueError("invalid window")
    if not isinstance(threshold, Decimal) or not threshold.is_finite() or not 0 < threshold < 1:
        raise ValueError("invalid threshold")
    history = deque(maxlen=window)
    previous = None
    result = []
    for bar in bars:
        if not isinstance(bar, Bar):
            raise TypeError("Bar required")
        time = bar.time.astimezone(timezone.utc)
        if previous is not None and time <= previous:
            raise ValueError("nonincreasing timestamp")
        previous = time
        direction = 0
        if len(history) == window:
            p = bar.close
            mean = sum(history) / window
            if name == "trend":
                direction = int(p > mean) - int(p < mean)
            elif name == "breakout":
                direction = int(p > max(history)) - int(p < min(history))
            else:
                direction = int(p < mean * (1-threshold)) - int(p > mean * (1+threshold))
        result.append(Observation(time, bar.close, direction))
        history.append(bar.close)
    return tuple(result)
