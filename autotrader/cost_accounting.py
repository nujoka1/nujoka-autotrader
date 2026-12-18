"""Hypothetical EUR/USD round-trip accounting; not calibrated broker costs."""
from dataclasses import dataclass
from decimal import Decimal

@dataclass(frozen=True)
class RoundTrip:
    units: Decimal
    entry_fill: Decimal
    exit_fill: Decimal
    commission_usd: Decimal
    financing_usd: Decimal
    direction: int

def net_usd(trade):
    """Actual side-specific fills already include spread and slippage.
    Financing is signed: positive credit, negative debit.
    Commission is total round-trip debit.
    """
    if not isinstance(trade, RoundTrip):
        raise ValueError("invalid trade")
    values = (trade.units, trade.entry_fill, trade.exit_fill,
              trade.commission_usd, trade.financing_usd)
    if any(not isinstance(v, Decimal) or not v.is_finite() for v in values):
        raise ValueError("finite Decimal values required")
    if min(trade.units, trade.entry_fill, trade.exit_fill) <= 0 or trade.commission_usd < 0:
        raise ValueError("invalid amount")
    if type(trade.direction) is not int or trade.direction not in (-1, 1):
        raise ValueError("invalid direction")
    return (trade.exit_fill - trade.entry_fill) * trade.units * trade.direction - trade.commission_usd + trade.financing_usd
