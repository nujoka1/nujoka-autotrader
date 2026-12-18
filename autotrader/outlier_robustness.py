"""Development-only diagnostics on closed, net-of-cost trade outcomes."""
from decimal import Decimal
from math import ceil

def diagnose(outcomes):
    values = tuple(outcomes)
    if not values or any(not isinstance(x, Decimal) or not x.is_finite() for x in values):
        raise ValueError("nonempty finite Decimal outcomes required")
    winners = sorted((x for x in values if x > 0), reverse=True)
    gross_profit = sum(winners, Decimal(0))
    total = sum(values, Decimal(0))
    def remove(count):
        removed = winners[:count]
        contribution = sum(removed, Decimal(0))
        remaining = len(values) - len(removed)
        net = total - contribution
        return {"removed": len(removed), "remaining": remaining,
                "net": net, "expectancy": net / remaining if remaining else None,
                "gross_profit_share": contribution / gross_profit if gross_profit else None}
    return {"trades": len(values), "net": total, "expectancy": total / len(values),
            "without_top_five": remove(5),
            "without_top_five_percent": remove(ceil(len(values) / 20)),
            "research_accepted": False}
