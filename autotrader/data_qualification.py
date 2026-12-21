"""Read-only synthetic EURUSD qualification evidence; never grants research use.

QDM structural validation is not timezone or completeness certification. The
test reference and calendar are explicit separate artifacts. Exact parity
against supplied bytes cannot independently authenticate their origin.
"""
import csv
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from itertools import zip_longest
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .development_boundary import development_month, guard_paths, path_month
from .qdm_bulk import HEADER
from .warehouse import sha
from .candle_store import EPOCH

SCHEMA = "synthetic_eurusd_qualification_v1"
REFERENCE_HEADER = ["timestamp_utc", "bid_points", "ask_points", "source_volume"]
REFERENCE_SCHEMA = "synthetic_utc_reference_v1"
CALENDAR_SCHEMA = "synthetic_market_calendar_v1"
PROVIDER = "test-dukascopy"
PRICE_SCALE = 100000
MAX_INT64 = 2**63 - 1
MAX_METADATA = 8 * 1024 * 1024
MAX_EQUAL_TIME_GROUP = 100000
UTC_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")
QDM_RE = re.compile(r"[0-9]{8} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{1,6}")
CLOSED_REASONS = {"weekend", "holiday", "rollover", "maintenance", "other_documented_closure"}


def _keys(value, fields):
    if type(value) is not dict or set(value) != set(fields):
        raise ValueError("invalid qualification metadata schema")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate metadata field")
        result[key] = value
    return result


def _metadata(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_METADATA+1)
    if len(data) > MAX_METADATA:
        raise ValueError("qualification metadata too large")
    return json.loads(data, object_pairs_hook=_unique_pairs), hashlib.sha256(data).hexdigest()


def _digest(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("invalid qualification fingerprint")
    return value


def _roots(raw, reference, calendar, first):
    paths = []
    for path, names in ((raw, ("manifest.json", "ticks.csv")),
                        (reference, ("manifest.json", "ticks-utc.csv")),
                        (calendar, ("calendar.json",))):
        if not isinstance(path, Path) or path_month(path.absolute()) != first:
            raise ValueError("explicit YYYY/MM qualification path required")
        guard_paths(path, first, names)
        paths.append(path.absolute())
    if any(a == b or a in b.parents or b in a.parents
           for i, a in enumerate(paths) for b in paths[i+1:]):
        raise ValueError("qualification roots must be separate")
    return paths


def _scaled_decimal(value, scale_places, *, positive):
    """Exact decimal scaling independent of ambient Decimal precision."""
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
    # Avoid unbounded exponent/coefficient arithmetic. Exact int64 scaling
    # is possible only if adjusted exponent is within these bounds.
    if not -scale_places <= number.adjusted() <= 18-scale_places:
        raise ValueError("numeric amount outside integer scale")
    sign, digits, exponent = number.as_tuple()
    if sign:
        raise ValueError("negative amount")
    coefficient = 0
    for digit in digits:
        coefficient = coefficient*10 + digit
    shift = exponent + scale_places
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


def _reference_int(value, *, positive):
    if not re.fullmatch(r"0|[1-9][0-9]{0,18}", value):
        raise ValueError("invalid canonical reference integer")
    num = int(value)
    if num > MAX_INT64 or (positive and num == 0):
        raise ValueError("reference integer outside scale")
    return num


def _utc(value):
    if type(value) is not str or UTC_RE.fullmatch(value) is None:
        raise ValueError("explicit UTC millisecond timestamp required")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def _minute(stamp):
    return (stamp-EPOCH)//timedelta(minutes=1)


def _month_bounds(first, last):
    return (datetime.combine(first, datetime.min.time(), timezone.utc),
            datetime.combine(last+timedelta(days=1), datetime.min.time(), timezone.utc))


def _rows(path, *, reference, begin, end):
    header = REFERENCE_HEADER if reference else HEADER
    previous = None
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != header:
            raise ValueError("unexpected qualification tick header")
        for row in reader:
            if len(row) != 4:
                raise ValueError("invalid qualification tick row")
            if reference:
                stamp = _utc(row[0])
                bid, ask = (_reference_int(v, positive=True) for v in row[1:3])
                volume = _reference_int(row[3], positive=False)
            else:
                if QDM_RE.fullmatch(row[0]) is None:
                    raise ValueError("invalid QDM millisecond timestamp")
                stamp = datetime.strptime(row[0], "%Y%m%d %H:%M:%S.%f").replace(tzinfo=timezone.utc)
                if stamp.microsecond % 1000:
                    raise ValueError("QDM sub-millisecond timestamp")
                bid, ask = (_scaled_decimal(v, 5, positive=True) for v in row[1:3])
                volume = _scaled_decimal(row[3], 0, positive=False)
            if not begin <= stamp < end or previous is not None and stamp < previous:
                raise ValueError("tick outside month or reversed chronology")
            if bid > ask:
                raise ValueError("crossed quote")
            previous = stamp
            yield stamp, bid, ask, volume


def _calendar_minutes(calendar, first, last):
    _keys(calendar, ("schema", "provider", "start", "end_inclusive", "local_zone", "windows"))
    if (calendar["schema"] != CALENDAR_SCHEMA or calendar["provider"] != PROVIDER
            or calendar["start"] != first.isoformat() or calendar["end_inclusive"] != last.isoformat()):
        raise ValueError("calendar identity or month mismatch")
    zone_name = calendar["local_zone"]
    if type(zone_name) is not str or not re.fullmatch(r"[A-Za-z0-9_+/-]{1,80}", zone_name):
        raise ValueError("invalid calendar IANA zone")
    try:
        zone = ZoneInfo(zone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("unknown calendar IANA zone") from exc
    begin, end = _month_bounds(first, last)
    cursor = begin
    opened = set()
    windows = calendar["windows"]
    if type(windows) is not list or not 1 <= len(windows) <= 44640:
        raise ValueError("invalid calendar windows")
    for window in windows:
        _keys(window, ("start_utc", "end_utc", "local_start", "local_end", "state", "reason"))
        start, stop = _utc(window["start_utc"]), _utc(window["end_utc"])
        if start != cursor or not start < stop <= end or any(
                t.second or t.microsecond for t in (start, stop)):
            raise ValueError("calendar hole, overlap, alignment or interval mismatch")
        # UTC -> local conversion resolves repeated fall-back times using
        # offsets, and rejects impossible/nonexistent local clock labels.
        if (window["local_start"] != start.astimezone(zone).isoformat(timespec="seconds")
                or window["local_end"] != stop.astimezone(zone).isoformat(timespec="seconds")):
            raise ValueError("calendar DST/local offset mismatch")
        if window["state"] == "open" and window["reason"] == "session":
            opened.update(range(_minute(start), _minute(stop)))
        elif window["state"] != "closed" or window["reason"] not in CLOSED_REASONS:
            raise ValueError("invalid calendar state/reason")
        cursor = stop
    if cursor != end or not opened:
        raise ValueError("calendar must classify entire month and include open minutes")
    return opened


def _gap_intervals(minutes):
    result = []
    for minute in sorted(minutes):
        if result and result[-1][1] == minute:
            result[-1][1] += 1
        else:
            result.append([minute, minute+1])
    return result


def _structural_metadata(meta, first, last):
    _keys(meta, ("sha256", "bytes", "ticks", "first", "last", "same_timestamp_rows",
                 "max_gap_ms", "observed_dates", "timezone", "calendar_reconciled"))
    _digest(meta["sha256"])
    if (any(type(meta[k]) is not int for k in ("bytes", "ticks", "same_timestamp_rows", "max_gap_ms"))
            or meta["bytes"] <= 0 or meta["ticks"] <= 0
            or not 0 <= meta["same_timestamp_rows"] < meta["ticks"] or meta["max_gap_ms"] < 0
            or meta["timezone"] != "unconfirmed" or meta["calendar_reconciled"] is not False):
        raise ValueError("invalid structural validation metadata")
    stamps = []
    for key in ("first", "last"):
        value = meta[key]
        if type(value) is not str:
            raise ValueError("invalid structural timestamp metadata")
        stamp = datetime.fromisoformat(value)
        if (stamp.tzinfo is not None or stamp.isoformat() != value or stamp.microsecond % 1000
                or not first <= stamp.date() <= last):
            raise ValueError("structural timestamp outside month")
        stamps.append(stamp)
    if stamps[1] < stamps[0]:
        raise ValueError("reversed structural timestamp metadata")
    days = meta["observed_dates"]
    if type(days) is not list or not days or any(type(day) is not str for day in days):
        raise ValueError("invalid structural observed dates")
    if sorted(set(days)) != days:
        raise ValueError("invalid structural observed dates")
    for value in days:
        day = date.fromisoformat(value)
        if day.isoformat() != value or not first <= day <= last:
            raise ValueError("structural observed date outside month")
    if days[0] != stamps[0].date().isoformat() or days[-1] != stamps[1].date().isoformat():
        raise ValueError("structural observed dates mismatch")


def qualify_synthetic_month(raw, reference, calendar, first, last):
    """Compare actual synthetic files; return a diagnostic, never qualification.

    The supplied reference is assumed to encode independently obtained
    same-provider UTC ticks, but independence is not established by this API.
    Every input is fingerprinted before/after use. Malformed/inconsistent
    material fails closed with an exception and all artifacts remain untouched.
    """
    development_month(first, last)
    raw, reference, calendar = _roots(raw, reference, calendar, first)
    rm, rf, cm = raw/"manifest.json", reference/"manifest.json", calendar/"calendar.json"
    source, ref = raw/"ticks.csv", reference/"ticks-utc.csv"
    # Check manifest date metadata and calendar structure before tick access.
    original, rm_sha = _metadata(rm)
    _keys(original, ("start", "end_inclusive", "validation"))
    refmeta, rf_sha = _metadata(rf)
    _keys(refmeta, ("schema", "provider", "start", "end_inclusive", "timezone",
                    "price_scale", "rows", "sha256"))
    for manifest in (original, refmeta):
        if manifest["start"] != first.isoformat() or manifest["end_inclusive"] != last.isoformat():
            raise ValueError("qualification manifest interval mismatch")
    if (refmeta["schema"] != REFERENCE_SCHEMA or refmeta["provider"] != PROVIDER
            or refmeta["timezone"] != "UTC" or type(refmeta["price_scale"]) is not int
            or refmeta["price_scale"] != PRICE_SCALE or type(refmeta["rows"]) is not int
            or refmeta["rows"] <= 0):
        raise ValueError("invalid synthetic reference metadata")
    _digest(refmeta["sha256"])
    _structural_metadata(original["validation"], first, last)
    calendar_data, cm_sha = _metadata(cm)
    opened = _calendar_minutes(calendar_data, first, last)
    artifacts = {"raw_manifest": rm, "raw_csv": source, "reference_manifest": rf,
                 "reference_csv": ref, "calendar": cm}
    fingerprints = {key: sha(path) for key, path in artifacts.items()}
    if (fingerprints["raw_manifest"] != rm_sha or fingerprints["reference_manifest"] != rf_sha
            or fingerprints["calendar"] != cm_sha or fingerprints["raw_csv"] != original["validation"]["sha256"]
            or fingerprints["reference_csv"] != refmeta["sha256"]):
        raise ValueError("qualification artifact hash mismatch")
    begin, end = _month_bounds(first, last)
    sentinel = object()
    first_stamp = previous = None
    group = set()
    count = equal = exact_duplicates = max_gap_ms = 0
    observed, observed_dates = set(), set()
    for left, right in zip_longest(_rows(source, reference=False, begin=begin, end=end),
                                   _rows(ref, reference=True, begin=begin, end=end), fillvalue=sentinel):
        if left is sentinel or right is sentinel or left != right:
            raise ValueError("UTC reference row parity mismatch at row "+str(count+1))
        stamp, bid, ask, volume = left
        if first_stamp is None:
            first_stamp = stamp
        if previous is not None:
            max_gap_ms = max(max_gap_ms, (stamp-previous)//timedelta(milliseconds=1))
        if stamp != previous:
            group.clear()
        else:
            equal += 1
        tick = (bid, ask, volume)
        if tick in group:
            exact_duplicates += 1
        group.add(tick)
        if len(group) > MAX_EQUAL_TIME_GROUP:
            raise ValueError("excessive equal-timestamp group")
        previous = stamp
        count += 1
        observed.add(_minute(stamp))
        observed_dates.add(stamp.date().isoformat())
    if not count or count != refmeta["rows"]:
        raise ValueError("qualification row count mismatch")
    # Reproduce the original QDM structural manifest from the independently
    # parsed, exactly scaled stream rather than trusting its summary fields.
    structural = {"sha256": fingerprints["raw_csv"], "bytes": source.stat().st_size,
                  "ticks": count, "first": first_stamp.replace(tzinfo=None).isoformat(),
                  "last": previous.replace(tzinfo=None).isoformat(), "same_timestamp_rows": equal,
                  "max_gap_ms": max_gap_ms, "observed_dates": sorted(observed_dates),
                  "timezone": "unconfirmed", "calendar_reconciled": False}
    if structural != original["validation"]:
        raise ValueError("QDM structural validation mismatch")
    # Catch mutation of any supplied evidence during audit.
    _roots(raw, reference, calendar, first)
    if fingerprints != {key: sha(path) for key, path in artifacts.items()}:
        raise ValueError("qualification artifacts changed during audit")
    missing = opened-observed
    closed_ticks = observed-opened
    issues = []
    if missing:
        issues.append("missing_expected_open_minutes")
    if closed_ticks:
        issues.append("ticks_in_expected_closed_minutes")
    if exact_duplicates:
        issues.append("exact_duplicate_rows_need_review")
    return {"schema": SCHEMA, "symbol": "EURUSD", "start": first.isoformat(),
            "end_inclusive": last.isoformat(), "synthetic_only": True,
            "status": "quarantine_review_required" if issues else "synthetic_consistent",
            "fingerprints": fingerprints, "raw_structural_verified": True,
            "supplied_reference_row_parity": True, "supplied_calendar_checked": True,
            "expected_open_minutes": len(opened), "observed_minutes": len(observed),
            "missing_open_minutes": len(missing), "missing_open_intervals": _gap_intervals(missing),
            "observed_closed_minutes": len(closed_ticks), "closed_tick_intervals": _gap_intervals(closed_ticks),
            "ticks": count, "same_timestamp_rows": equal, "exact_duplicate_rows": exact_duplicates,
            "max_gap_ms": max_gap_ms,
            "price_scale": PRICE_SCALE, "calendar_zone": calendar_data["local_zone"],
            "issues": issues, "independent_source_authenticated": False,
            "timezone_qualified": False, "source_count_independently_verified": False,
            "calendar_reconciled": False, "warehouse_row_parity_verified": False,
            "research_accepted": False, "trading_authorized": False}
