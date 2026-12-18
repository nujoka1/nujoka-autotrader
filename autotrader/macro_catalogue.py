"""Development-only macro catalogue; no network or trading authority."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import MappingProxyType
import re

START = date(2015, 1, 1)
END = date(2024, 12, 31)

@dataclass(frozen=True)
class Series:
    frequency: str
    domain: str

CATALOGUE = MappingProxyType({
    "FEDFUNDS": Series("monthly", "signed"),
    "DFEDTARU": Series("daily", "signed"),
    "DFEDTARL": Series("daily", "signed"),
    "ECBDFR": Series("daily", "signed"),
    "CPIAUCSL": Series("monthly", "positive"),
    "CPILFESL": Series("monthly", "positive"),
    "PCEPI": Series("monthly", "positive"),
    "PCEPILFE": Series("monthly", "positive"),
    "PAYEMS": Series("monthly", "nonnegative"),
    "UNRATE": Series("monthly", "nonnegative"),
    "ICSA": Series("weekly_saturday", "nonnegative"),
    "GDPC1": Series("quarterly", "positive"),
    "INDPRO": Series("monthly", "positive"),
    "DGS2": Series("daily", "signed"),
    "DGS10": Series("daily", "signed"),
    "T10Y2Y": Series("daily", "signed"),
    "VIXCLS": Series("daily", "nonnegative"),
    "DTWEXBGS": Series("daily", "positive"),
    "DEXUSEU": Series("daily", "positive"),
    "DCOILWTICO": Series("daily", "signed"),
})

def parse_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("invalid date")
    return date.fromisoformat(value)

def qualify(series_id, row, start=START, end=END):
    """Validate a date-precision interval, not a publication timestamp."""
    if series_id not in CATALOGUE:
        raise ValueError("unknown series")
    if type(start) is not date or type(end) is not date or not START <= start <= end <= END:
        raise ValueError("invalid development window")
    if not isinstance(row, dict) or set(row) != {"date", "realtime_start", "realtime_end", "value"}:
        raise ValueError("invalid row schema")
    observed, lo, hi = (parse_date(row[k]) for k in ("date", "realtime_start", "realtime_end"))
    if not start <= observed <= end or not start <= lo <= hi <= end:
        raise ValueError("outside development window")
    spec = CATALOGUE[series_id]
    if spec.frequency in ("monthly", "quarterly") and observed.day != 1:
        raise ValueError("invalid period start")
    if spec.frequency == "quarterly" and observed.month not in (1, 4, 7, 10):
        raise ValueError("invalid quarter")
    if spec.frequency == "weekly_saturday" and observed.weekday() != 5:
        raise ValueError("invalid weekly period")
    value = row["value"]
    if not isinstance(value, str):
        raise ValueError("invalid value")
    if value != ".":
        if len(value) > 64 or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
            raise ValueError("invalid decimal")
        number = Decimal(value)
        if spec.domain == "positive" and number <= 0:
            raise ValueError("nonpositive value")
        if spec.domain == "nonnegative" and number < 0:
            raise ValueError("negative value")
    return dict(row)
