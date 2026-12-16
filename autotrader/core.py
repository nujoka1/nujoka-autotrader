"""Pure arithmetic helpers for simulation; no broker access."""
from decimal import Decimal


def net_pnl(gross: Decimal, costs: Decimal) -> Decimal:
    if not isinstance(gross, Decimal) or not isinstance(costs, Decimal):
        raise TypeError('Decimal inputs required')
    if not gross.is_finite() or not costs.is_finite() or costs < 0:
        raise ValueError('finite values and nonnegative costs required')
    return gross - costs
