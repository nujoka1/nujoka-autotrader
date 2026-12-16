"""Conservative hypothetical USD-quoted instrument sizing, not a broker adapter."""
from decimal import Decimal, ROUND_FLOOR

def size_units(equity, risk_fraction, stop_distance, cost_per_unit, step, minimum, max_units):
    values = (equity, risk_fraction, stop_distance, cost_per_unit, step, minimum, max_units)
    if any(not isinstance(v, Decimal) or not v.is_finite() for v in values):
        raise ValueError("finite Decimal inputs required")
    if not (equity > 0 and 0 < risk_fraction <= Decimal("0.01") and stop_distance > 0
            and cost_per_unit >= 0 and step > 0 and minimum > 0 and max_units >= minimum):
        raise ValueError("invalid limits")
    raw = min(equity*risk_fraction/(stop_distance+cost_per_unit), max_units)
    units = (raw/step).to_integral_value(rounding=ROUND_FLOOR)*step
    return units if units >= minimum else Decimal(0)
