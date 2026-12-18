"""Closed-trade, post-cost research diagnostics; not a promotion gate."""

from dataclasses import dataclass
from decimal import Decimal
from .cost_accounting import RoundTrip, net_usd
from .outlier_robustness import diagnose

ZERO = Decimal(0)


@dataclass(frozen=True)
class ClosedTrade:
    trade: RoundTrip
    initial_risk_usd: Decimal


def summarize(trades):
    """Chronological, non-overlapping closed trades (caller must establish).

    Initial risk is the frozen pre-entry USD risk estimate; never use the
    realized loss as the denominator. Drawdown here is closed-PnL drawdown,
    not marked-to-market equity drawdown. Empty input is the cash control.
    """
    entries = tuple(trades)
    values = []
    multiples = []
    for entry in entries:
        if (type(entry) is not ClosedTrade
                or not isinstance(entry.initial_risk_usd, Decimal)
                or not entry.initial_risk_usd.is_finite()
                or entry.initial_risk_usd <= ZERO):
            raise ValueError("positive finite initial risk required")
        pnl = net_usd(entry.trade)
        if not pnl.is_finite():
            raise ValueError("nonfinite net outcome")
        values.append(pnl)
        multiples.append(pnl / entry.initial_risk_usd)

    count = len(values)
    profit = sum((v for v in values if v > ZERO), ZERO)
    loss = -sum((v for v in values if v < ZERO), ZERO)
    cumulative = peak = drawdown = ZERO
    for value in values:
        cumulative += value
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
    return {
        "protocol": "closed_trade_diagnostics_v1",
        "closed_trades": count,
        "net_usd": cumulative,
        "net_r": sum(multiples, ZERO),
        "expectancy_usd": cumulative / count if count else None,
        "expectancy_r": sum(multiples, ZERO) / count if count else None,
        "profit_factor": profit / loss if loss else None,
        "closed_pnl_drawdown_usd": drawdown,
        "outlier_diagnostics_usd": diagnose(values) if count else None,
        "marked_to_market_drawdown_verified": False,
        "cost_calibration_verified": False,
        "research_accepted": False,
        "trading_authorized": False,
    }
