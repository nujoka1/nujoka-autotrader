"""Exact scalar reference primitives; no file or broker access."""
import re
from datetime import datetime

SCALES = {"EURUSD": 5, "GBPUSD": 5, "USDJPY": 3,
          "USDCHF": 5, "AUDUSD": 5, "USDCAD": 5, "XAUUSD": 3}
MAX_POINTS = (1 << 63) - 1
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_STAMP = re.compile(r"[0-9]{8} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}")


def price_points(symbol: str, value: str) -> int:
    """Reject unsupported precision instead of rounding."""
    if symbol not in SCALES:
        raise ValueError("unsupported instrument")
    if not isinstance(value, str) or len(value) > 32 or not _NUMBER.fullmatch(value):
        raise ValueError("invalid price token")
    digits = SCALES[symbol]
    whole, _, fraction = value.partition(".")
    if len(fraction.rstrip("0")) > digits:
        raise ValueError("unsupported price precision")
    points = int(whole) * 10**digits + int(fraction[:digits].ljust(digits, "0"))
    if not 0 < points <= MAX_POINTS:
        raise ValueError("price outside int64 range")
    return points


def timestamp(value: str) -> datetime:
    """Parse source clock label; never infer UTC qualification."""
    if not isinstance(value, str) or not _STAMP.fullmatch(value):
        raise ValueError("invalid millisecond timestamp")
    return datetime.fromisoformat(value[:4] + "-" + value[4:6] + "-" + value[6:])
