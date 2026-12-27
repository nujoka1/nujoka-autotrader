"""File-free, synthetic-only EURUSD source-clock comparison diagnostic.

No acquisition, file admission, calendar assertion or real research release.
The caller supplies already-generated QDM-shaped rows and BI5 fixture bytes.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from itertools import zip_longest

from .history import MAX_COMPRESSED, decode_hour
from .price_units import parse_point_price, quote_points
from .warehouse import parse_qdm_timestamp

PILOT_DAYS = (date(2016, 12, 5), date(2024, 3, 11), date(2024, 10, 28))
HOUR = timedelta(hours=1)
MAX_ROWS = 2_000_000
PROTOCOL = "synthetic_source_clock_day_v1"


def _reference_plan(day, hours):
    if type(day) is not date or day not in PILOT_DAYS:
        raise ValueError("predeclared development pilot day required")
    start = datetime.combine(day, datetime.min.time(), timezone.utc)
    if type(hours) is not tuple or len(hours) != 24:
        raise ValueError("all 24 explicit reference hours required")
    # Validate the entire hour inventory before consuming any row or decoder.
    for i, item in enumerate(hours):
        if (type(item) is not tuple or len(item) != 2
                or type(item[0]) is not datetime or item[0].utcoffset() != timedelta(0)
                or item[0] != start + i * HOUR
                or type(item[1]) is not bytes or not 0 < len(item[1]) <= MAX_COMPRESSED):
            raise ValueError("missing, invalid or out-of-order reference hour")
    return start


def _qdm_rows(rows, start):
    end = start + timedelta(days=1)
    previous = None
    for row in rows:
        if (type(row) not in (tuple, list) or len(row) != 4
                or any(type(v) is not str or not 1 <= len(v) <= 128 for v in row)):
            raise ValueError("invalid QDM fixture row")
        stamp = parse_qdm_timestamp(row[0])
        if not start <= stamp < end or previous is not None and stamp < previous:
            raise ValueError("QDM fixture outside pilot day or reversed")
        bid, ask = quote_points(*(parse_point_price(v) for v in row[1:3]))
        try:
            volume = Decimal(row[3])
        except InvalidOperation as exc:
            raise ValueError("invalid QDM volume token") from exc
        if not volume.is_finite() or volume < 0:
            raise ValueError("invalid QDM volume")
        # Source volume is deliberately NOT compared; units/transformation
        # have not been established. Preserve all rows, including duplicates.
        previous = stamp
        yield stamp, bid, ask


def _reference_rows(hours):
    for hour, payload in hours:
        stream = iter(decode_hour(payload, hour))
        while True:
            # Legacy decoder uses Decimal division. Constrain precision for
            # exact EURUSD points without modifying the caller's context.
            with localcontext() as ctx:
                ctx.prec = 50
                try:
                    tick = next(stream)
                except StopIteration:
                    break
                bid, ask = quote_points(parse_point_price(str(tick.bid)),
                                        parse_point_price(str(tick.ask)))
            yield tick.time, bid, ask


def compare_synthetic_day(day, qdm_rows, reference_hours):
    """Exact ordered UTC-hypothesis quote parity for a generated fixture day.

    Does not establish origin or actual coverage of an acquired reference.
    Missing/extra/shifted rows (even same-timestamp duplicates) fail closed.
    No sorting, offset fitting, tolerance, deduplication or forward filling.
    A missing hour is unresolved, not an assumed market closure.
    """
    start = _reference_plan(day, reference_hours)
    count = equal = 0
    previous = None
    sentinel = object()
    for left, right in zip_longest(_qdm_rows(qdm_rows, start),
                                   _reference_rows(reference_hours),
                                   fillvalue=sentinel):
        if count >= MAX_ROWS:
            raise ValueError("pilot row limit")
        if left is sentinel or right is sentinel or left != right:
            raise ValueError("reference quote parity mismatch at row " + str(count + 1))
        if left[0] == previous:
            equal += 1
        previous = left[0]
        count += 1
    if not count:
        raise ValueError("empty pilot comparison")
    return {"protocol": PROTOCOL, "day": day.isoformat(), "status": "synthetic_consistent",
            "synthetic_only": True, "matched_rows": count, "same_timestamp_rows": equal,
            "reference_hours": 24, "supplied_quote_parity": True,
            "volume_parity_verified": False, "independent_source_authenticated": False,
            "dataset_provenance_verified": False, "timezone_qualified": False,
            "calendar_reconciled": False, "research_authorized": False,
            "trading_authorized": False}
