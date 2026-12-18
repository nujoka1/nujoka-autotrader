"""Qualification-only FRED/ALFRED CPI pilot. No market or broker access."""
import argparse
import hashlib
import http.client
import json
import os
import re
import tempfile
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib import error, parse, request

SERIES = "CPIAUCSL"
START = date(2016, 12, 1)
END = date(2024, 12, 31)  # Inclusive development cutoff.
BASE = "https://api.stlouisfed.org/fred/"
PAGE = 1000
MAX_ROWS = 100000
MAX_BYTES = 8 * 1024 * 1024
RETRYABLE = {429, 500, 502, 503, 504}
PAGE_PAUSE_SECONDS = 1
RATE_LIMIT_PAUSE_SECONDS = 60


class AcquisitionError(Exception):
    """Sanitized acquisition failure."""


class VintageUnavailable(AcquisitionError):
    """Provider explicitly reported that a series has no ALFRED history."""


_ALFRED_UNAVAILABLE = (
    "Bad Request. The series does not exist in ALFRED but may exist in FRED. "
    "Try setting realtime_start and realtime_end to today's date or removing "
    "the realtime_start and realtime_end variables."
)


def _is_alfred_unavailable(exc, endpoint, params):
    # Only classify the exact known provider error on an initial historical
    # observations page. Never reveal or persist the provider's error body.
    if (exc.code != 400 or endpoint != "series/observations"
            or params.get("offset") != 0
            or not {"realtime_start", "realtime_end"} <= params.keys()):
        return False
    try:
        raw = exc.read(8193)
        if len(raw) > 8192:
            return False
        payload = json.loads(raw, object_pairs_hook=unique_object,
                             parse_constant=reject_constant)
        return (isinstance(payload, dict) and type(payload.get("error_code")) is int
                and payload["error_code"] == 400
                and isinstance(payload.get("error_message"), str)
                and " ".join(payload["error_message"].split()) == _ALFRED_UNAVAILABLE)
    except (AttributeError, TypeError, ValueError, OSError, http.client.HTTPException, RecursionError):
        return False


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def reject_constant(_):
    raise ValueError("nonstandard JSON constant")


def fetch(endpoint, params, key, *, opener=None, sleeper=time.sleep):
    """Fetch only two fixed official endpoints; never include URLs in errors."""
    if endpoint not in ("series", "series/observations"):
        raise AcquisitionError("invalid endpoint")
    if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9]{32}", key):
        raise AcquisitionError("missing or invalid FRED_API_KEY")
    if "api_key" in params or "file_type" in params:
        raise AcquisitionError("invalid request parameters")
    encoded = parse.urlencode({**params, "api_key": key, "file_type": "json"})
    url = BASE + endpoint + "?" + encoded
    opener = opener or request.build_opener(NoRedirect()).open
    for attempt in range(3):
        try:
            with opener(url, timeout=30) as response:
                data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise AcquisitionError("response size limit exceeded")
            result = json.loads(data, object_pairs_hook=unique_object,
                                parse_constant=reject_constant)
            if not isinstance(result, dict) or "error_code" in result:
                raise AcquisitionError("invalid API response")
            return result
        except error.HTTPError as exc:
            status = exc.code
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            try:
                unavailable = _is_alfred_unavailable(exc, endpoint, params)
            finally:
                exc.close()
            if unavailable:
                raise VintageUnavailable("ALFRED historical vintage unavailable") from None
            if status not in RETRYABLE or attempt == 2:
                raise AcquisitionError("FRED HTTP status " + str(status)) from None
            if status == 429 or retry_after is not None:
                # Do not retry sooner than instructed. Defer nonnumeric or
                # longer server delays to a later operator-controlled run.
                if retry_after is not None and (
                    not re.fullmatch(r"[0-9]{1,6}", retry_after.strip())
                    or int(retry_after) > RATE_LIMIT_PAUSE_SECONDS
                ):
                    raise AcquisitionError("provider requested later retry") from None
                sleeper(RATE_LIMIT_PAUSE_SECONDS)
                continue
        except (error.URLError, TimeoutError, OSError, http.client.HTTPException):
            if attempt == 2:
                raise AcquisitionError("FRED connection failed") from None
        except (ValueError, UnicodeError, RecursionError):
            raise AcquisitionError("invalid API JSON") from None
        sleeper(2 ** attempt)
    raise AcquisitionError("retry limit reached")


def valid_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise AcquisitionError("invalid date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise AcquisitionError("invalid date") from None


def qualify_row(row, start, end):
    if not isinstance(row, dict) or set(row) != {
        "date", "realtime_start", "realtime_end", "value"
    }:
        raise AcquisitionError("unexpected observation schema")
    observed, lo, hi = (
        valid_date(row[field]) for field in ("date", "realtime_start", "realtime_end")
    )
    if not START <= start <= observed <= end <= END or not start <= lo <= hi <= end:
        raise AcquisitionError("observation or vintage outside development request")
    value = row["value"]
    if not isinstance(value, str):
        raise AcquisitionError("invalid observation value")
    # This adapter is explicitly CPIAUCSL, a monthly positive index.
    # A vintage cannot precede the observation month.
    if observed.day != 1 or observed > lo:
        raise AcquisitionError("invalid CPI observation chronology")
    if value != "." and (len(value) > 64
            or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value)
            or Decimal(value) <= 0):
        raise AcquisitionError("invalid CPI observation value")
    return dict(row)


def collect(key, *, start=START, end=END, get=fetch, sleeper=time.sleep):
    """Collect date-precision intervals only; no implied publication timestamps."""
    if type(start) is not date or type(end) is not date or not START <= start <= end <= END:
        raise AcquisitionError("development dates required")
    params = {
        "series_id": SERIES,
        "realtime_start": start.isoformat(),
        "realtime_end": end.isoformat(),
        "observation_start": start.isoformat(),
        "observation_end": end.isoformat(),
        "output_type": 1,
        "units": "lin",
        "sort_order": "asc",
        "limit": PAGE,
    }
    rows = []
    total = None
    intervals = {}
    previous_observed = None
    expected = {k: params[k] for k in (
        "realtime_start", "realtime_end", "observation_start", "observation_end",
        "units", "output_type", "sort_order", "limit"
    )}
    expected.update(file_type="json", order_by="observation_date")
    while total is None or len(rows) < total:
        if rows:
            sleeper(PAGE_PAUSE_SECONDS)
        payload = get("series/observations", {**params, "offset": len(rows)}, key)
        # Verify the provider's documented response envelope, not just row dates.
        if not isinstance(payload, dict) or any(
            type(payload.get(k)) is not type(v) or payload[k] != v
            for k, v in expected.items()
        ):
            raise AcquisitionError("FRED response does not match requested window")
        count, offset, page = (payload.get(k) for k in ("count", "offset", "observations"))
        if (type(count) is not int or not 1 <= count <= MAX_ROWS
                or type(offset) is not int or offset != len(rows)
                or not isinstance(page, list)
                or len(page) != min(PAGE, count - offset)
                or (total is not None and total != count)):
            raise AcquisitionError("invalid or inconsistent pagination")
        total = count
        for item in page:
            row = qualify_row(item, start, end)
            if previous_observed is not None and row["date"] < previous_observed:
                raise AcquisitionError("nonmonotonic observation dates")
            previous_observed = row["date"]
            span = (row["realtime_start"], row["realtime_end"])
            intervals.setdefault(row["date"], []).append(span)
            rows.append(row)

    for spans in intervals.values():
        spans.sort()
        if any(left[1] >= right[0] for left, right in zip(spans, spans[1:])):
            raise AcquisitionError("duplicate or overlapping vintage intervals")
    if not any(row["value"] != "." for row in rows):
        raise AcquisitionError("all observations missing")
    rows.sort(key=lambda row: (row["date"], row["realtime_start"], row["realtime_end"]))
    payload = canonical(rows)
    return {
        "manifest": {
            "schema_version": 2,
            "source": "FRED/ALFRED",
            "endpoint": BASE + "series/observations",
            "series_id": SERIES,
            "query": {**params, "file_type": "json"},
            "provider_reported_count": total,
            "retrieved_utc": datetime.now(timezone.utc).isoformat(),
            "partition": "development_qualification_only",
            "licensing_status": "pending",
            "timestamp_precision": "date_only",
            "publication_timestamp": None,
            "availability_timestamp": None,
            "intraday_eligible": False,
            "research_accepted": False,
            "vintage_completeness_verified": False,
            "rows": len(rows),
            "unique_observation_months": len(intervals),
            "missing_values": sum(row["value"] == "." for row in rows),
            "observations_sha256": hashlib.sha256(payload).hexdigest(),
        },
        "observations": rows,
    }


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def publish(path, bundle):
    """Publish a complete bundle without overwriting an existing artifact."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            out.write(canonical(bundle) + b"\n")
            out.flush()
            os.fsync(out.fileno())
        os.link(tmp, path)  # Atomic, exclusive publication on local Ubuntu.
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start", type=date.fromisoformat, default=START)
    p.add_argument("--end", type=date.fromisoformat, default=END)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    root = Path.cwd() / "data" / "macro_staging"
    if root.parent.is_symlink() or root.is_symlink():
        p.error("data/macro_staging must be a local, non-symlink directory")
    output = args.output.resolve()
    if not output.is_relative_to(root.resolve()) or args.output.suffix != ".json":
        p.error("output must be a JSON file within data/macro_staging")
    if output.exists() or args.output.is_symlink():
        p.error("output exists")
    try:
        bundle = collect(os.environ.get("FRED_API_KEY"), start=args.start, end=args.end)
        publish(output, bundle)
    except AcquisitionError as exc:
        p.error(str(exc))
    except OSError:
        p.error("local publication failed; inspect destination before retrying")
    print(json.dumps({k: bundle["manifest"][k] for k in (
        "series_id", "rows", "unique_observation_months", "missing_values",
        "observations_sha256", "research_accepted"
    )}))


if __name__ == "__main__":
    main()

