"""Offline one-interval directional benchmark, not broker execution."""
from dataclasses import dataclass
from decimal import Decimal
from .strategies import signals, NAMES

@dataclass(frozen=True)
class Report:
    strategy: str
    intervals: int
    gross: Decimal
    costs: Decimal
    net: Decimal
    wins: int
    losses: int
    max_drawdown: Decimal

def evaluate(bars, strategy, window=20, round_trip_cost=Decimal("0.0002")):
    """Evaluate a hypothetical unit of exposure from next close to subsequent close.

    A signal at close t can first enter at close t+1 and exit at close t+2.
    Each nonzero observation is treated as an independent round trip.
    No leverage, stops, sizing, margin or intrabar execution are modeled.
    Results are quote currency per unit, not account returns.
    """
    if (not isinstance(round_trip_cost, Decimal) or
            not round_trip_cost.is_finite() or round_trip_cost < 0):
        raise ValueError("invalid round trip cost")
    obs = signals(bars, strategy, window)
    gross = costs = equity = peak = drawdown = Decimal(0)
    wins = losses = count = 0
    for i in range(len(obs)-2):
        direction = obs[i].direction
        if not direction:
            continue
        pnl = direction * (obs[i+2].close - obs[i+1].close)
        gross += pnl
        costs += round_trip_cost
        net = pnl - round_trip_cost
        equity += net
        peak = max(peak, equity)
        drawdown = max(drawdown, peak-equity)
        count += 1
        wins += int(net > 0)
        losses += int(net < 0)
    return Report(strategy, count, gross, costs, gross-costs, wins, losses, drawdown)

def compare(bars, window=20, round_trip_cost=Decimal("0.0002")):
    data = tuple(bars)
    return tuple(evaluate(data, name, window, round_trip_cost) for name in NAMES)
