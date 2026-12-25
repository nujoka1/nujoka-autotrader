"""Exact conservative USD-quoted instrument sizing, not a broker adapter."""
from decimal import Decimal
from fractions import Fraction

# Defensive arithmetic bounds; not trading policy or broker limits.
MAX_DECIMAL_DIGITS = 128
MAX_DECIMAL_EXPONENT = 128


def exact(value):
    """Convert bounded finite Decimal input to its exact rational value."""
    if type(value) is not Decimal or not value.is_finite():
        raise ValueError("finite Decimal inputs required")
    _, digits, exponent = value.as_tuple()
    if len(digits) > MAX_DECIMAL_DIGITS or abs(exponent) > MAX_DECIMAL_EXPONENT:
        raise ValueError("Decimal arithmetic bounds exceeded")
    return Fraction(value)


def decimal_exact(value):
    """Convert a terminating fraction without ambient Decimal context rounding."""
    numerator, denominator = value.numerator, value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        raise ValueError("nonterminating Decimal output")
    scale = max(twos, fives)
    coefficient = abs(numerator) * 2**(scale-twos) * 5**(scale-fives)
    return Decimal((int(numerator < 0), tuple(map(int, str(coefficient))), -scale))


def floor_units(cap, step, minimum):
    """All arguments are exact Fractions. Grid is zero-anchored as before."""
    units = (cap // step) * step
    return units if units >= minimum else Fraction(0)


def conservative_margin(value, budget):
    """Exact finite margin, or upper bound at 18 fractional USD places.

    The exact rational comparison has already proved value <= budget. The
    (terminating) budget is also a valid upper bound if the display ceiling
    lies just above it. No rounded margin is used for sizing.
    """
    try:
        return decimal_exact(value)
    except ValueError:
        scale = 10**18
        ceiling = Fraction(-(-value.numerator * scale // value.denominator), scale)
        return decimal_exact(min(ceiling, budget))


def size_units(equity, risk_fraction, stop_distance, cost_per_unit, step, minimum, max_units):
    equity, risk_fraction, stop_distance, cost_per_unit, step, minimum, max_units = map(
        exact, (equity, risk_fraction, stop_distance, cost_per_unit, step, minimum, max_units))
    if not (equity > 0 and 0 < risk_fraction <= Fraction(1, 100) and stop_distance > 0
            and cost_per_unit >= 0 and step > 0 and minimum > 0 and max_units >= minimum):
        raise ValueError("invalid limits")
    cap = min(equity * risk_fraction / (stop_distance + cost_per_unit), max_units)
    return decimal_exact(floor_units(cap, step, minimum))
