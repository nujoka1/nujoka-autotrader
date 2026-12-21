"""EURUSD integer price/storage contract; no broker-specific sizing rules."""
import re
from decimal import Decimal, InvalidOperation
from typing import NewType

# Static unit names preserve the established integer CSV/Parquet ABI.
# Runtime boundaries additionally check types, ranges and artifact scale.
PointPrice = NewType("PointPrice", int)
DoubledPointPrice = NewType("DoubledPointPrice", int)
PointDelta = NewType("PointDelta", int)
DoubledPointDelta = NewType("DoubledPointDelta", int)
POINT_SCALE = 100000
DOUBLED_SCALE = 200000
POINTS_PER_PIP = 10
DOUBLED_PER_PIP = 20
MAX_INT64 = 2**63 - 1
MAX_POINT_PRICE = MAX_INT64//2  # bid/ask doubling must fit signed int64.


def scaled_integer(value, scale_places, *, positive):
    """Parse decimal text using integer arithmetic, never context rounding."""
    if type(scale_places) is not int or not 0 <= scale_places <= 5:
        raise ValueError("invalid integer scale")
    if (type(value) is not str or not 1 <= len(value) <= 128
            or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?", value)):
        raise ValueError("invalid numeric token")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal token") from exc
    if not number.is_finite() or number < 0 or (positive and number == 0):
        raise ValueError("invalid numeric amount")
    if number == 0:
        return 0
    if not -scale_places <= number.adjusted() <= 18-scale_places:
        raise ValueError("numeric amount outside integer scale")
    sign, digits, exponent = number.as_tuple()
    if sign:
        raise ValueError("negative amount")
    coefficient = 0
    for digit in digits:
        coefficient = coefficient*10 + digit
    shift = exponent+scale_places
    if shift >= 0:
        if shift > 18:
            raise ValueError("numeric amount outside integer scale")
        result = coefficient*10**shift
    else:
        places = -shift
        if places > len(digits):
            raise ValueError("fractional integer amount")
        result, remainder = divmod(coefficient, 10**places)
        if remainder:
            raise ValueError("fractional integer amount")
    if not 0 <= result <= MAX_INT64 or (positive and result == 0):
        raise ValueError("numeric amount outside integer scale")
    return result


def point_price(value: int) -> PointPrice:
    if type(value) is not int or not 0 < value <= MAX_POINT_PRICE:
        raise ValueError("invalid point price or doubled-price overflow")
    return PointPrice(value)


def doubled_price(value: int) -> DoubledPointPrice:
    if type(value) is not int or not 0 < value <= MAX_INT64:
        raise ValueError("invalid doubled-point price")
    return DoubledPointPrice(value)


def parse_point_price(value: str) -> PointPrice:
    return point_price(scaled_integer(value, 5, positive=True))


def parse_source_volume(value: str) -> int:
    return scaled_integer(value, 0, positive=False)


def source_volume(value: int) -> int:
    if type(value) is not int or not 0 <= value <= MAX_INT64:
        raise ValueError("invalid integer source volume")
    return value


def quote_points(bid: int, ask: int) -> tuple[PointPrice, PointPrice]:
    bid, ask = point_price(bid), point_price(ask)
    if bid > ask:
        raise ValueError("crossed quote")
    return bid, ask


def quote_x2(bid: int, ask: int) -> tuple[DoubledPointPrice, DoubledPointPrice, DoubledPointPrice]:
    """Bid, ask, and exact midpoint at doubled scale; no midpoint rounding."""
    bid, ask = quote_points(bid, ask)
    return DoubledPointPrice(2*bid), DoubledPointPrice(2*ask), DoubledPointPrice(bid+ask)


def _exact_decimal(coefficient, exponent):
    sign = int(coefficient < 0)
    return Decimal((sign, tuple(int(c) for c in str(abs(coefficient))), exponent))


def points_to_quote(price: PointPrice) -> Decimal:
    return _exact_decimal(point_price(price), -5)


def doubled_to_quote(price: DoubledPointPrice) -> Decimal:
    return _exact_decimal(5*doubled_price(price), -6)


def _delta(value):
    if type(value) is not int or abs(value) > MAX_INT64:
        raise ValueError("invalid signed price displacement")
    return value


def points_to_pips(delta: PointDelta) -> Decimal:
    return _exact_decimal(_delta(delta), -1)


def doubled_to_pips(delta: DoubledPointDelta) -> Decimal:
    return _exact_decimal(5*_delta(delta), -2)
