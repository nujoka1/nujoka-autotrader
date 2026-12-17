"""Offline account benchmark; no broker connectivity or live execution."""
from dataclasses import dataclass
from datetime import timezone
from decimal import Decimal as D
from .replay import Bar
from .strategies import signals
from .sizing import size_units

@dataclass(frozen=True)
class Quote:
    time: object
    bid: D
    ask: D

    def __post_init__(self):
        Bar(self.time, self.bid)
        Bar(self.time, self.ask)
        if self.ask < self.bid:
            raise ValueError("crossed quote")

@dataclass(frozen=True)
class Limits:
    initial: D = D("100")
    risk: D = D(".0025")
    daily_loss: D = D(".01")
    drawdown: D = D(".05")
    minimum: D = D("1000")
    step: D = D("1000")
    max_units: D = D("10000")
    leverage: D = D("1")
    distance: D = D(".001")
    commission: D = D(".0001")
    slippage: D = D(".00005")
    max_spread: D = D(".0003")

    def __post_init__(self):
        if any(not isinstance(v,D) or not v.is_finite() for v in vars(self).values()):
            raise ValueError("finite Decimal limits required")
        if not (self.initial > 0 and 0 < self.risk <= D(".01")
                and 0 < self.daily_loss <= 1 and 0 < self.drawdown <= 1
                and 0 < self.minimum <= self.max_units and self.step > 0
                and 1 <= self.leverage <= 30 and self.distance > 0
                and min(self.commission,self.slippage,self.max_spread) >= 0):
            raise ValueError("invalid limits")

@dataclass(frozen=True)
class Result:
    equity: D
    peak: D
    drawdown: D
    trades: int
    rejected: int
    halted: bool
    daily_blocks: int

def benchmark(quotes, strategy, limits=Limits(), window=20):
    """One-interval paper trades using delayed bid/ask samples.

    USD account, EUR/USD-like linear quote currency. No intrainterval stop
    guarantee. Loss limits are evaluated at realized exits; gaps may exceed
    them. No overnight financing or actual broker margin specifications.
    Entries use a fixed UTC cutoff, never the next quote's date.
    Unexpected gaps are realized at the next observed quote.
    """
    q = tuple(quotes)
    if any(not isinstance(x, Quote) for x in q):
        raise TypeError("Quote required")
    obs = signals((Bar(x.time,(x.bid+x.ask)/2) for x in q),strategy,window)
    equity = peak = day_start = limits.initial
    dd = D(0)
    trades = rejected = daily_blocks = 0
    halted = False
    day = None
    for i in range(len(q)-2):
        entry, exit = q[i+1],q[i+2]
        today = entry.time.astimezone(timezone.utc).date()
        if today != day:
            day, day_start = today, equity
        direction = obs[i].direction
        if not direction:
            continue
        if halted:
            rejected += 1
            continue
        if equity <= day_start*(1-limits.daily_loss):
            daily_blocks += 1
            rejected += 1
            continue
        spread = entry.ask-entry.bid
        if spread > limits.max_spread or entry.time.astimezone(timezone.utc).hour == 23:
            rejected += 1
            continue
        cap = min(limits.max_units,equity*limits.leverage/(entry.ask+limits.slippage))
        if cap < limits.minimum:
            rejected += 1
            continue
        cost = spread+limits.commission+2*limits.slippage
        units = size_units(equity,limits.risk,limits.distance,cost,limits.step,limits.minimum,cap)
        if units == 0:
            rejected += 1
            continue
        gross = exit.bid-entry.ask if direction > 0 else entry.bid-exit.ask
        equity += units*(gross-limits.commission-2*limits.slippage)
        trades += 1
        peak = max(peak,equity)
        dd = max(dd,(peak-equity)/peak)
        halted = equity <= 0 or dd >= limits.drawdown
    return Result(equity,peak,dd,trades,rejected,halted,daily_blocks)
