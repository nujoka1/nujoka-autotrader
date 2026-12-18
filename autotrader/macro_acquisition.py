"""Qualification-only FRED/ALFRED CPI pilot. No market or broker access."""
import argparse
import hashlib
import json
import os
import re
import tempfile
import time
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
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


class AcquisitionError(Exception):
    """Sanitized acquisition failure."""


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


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
            result = json.loads(data)
            if not isinstance(result, dict) or "error_code" in result:
                raise AcquisitionError("invalid API response")
            return result
        except error.HTTPError as exc:
            status = exc.code
            if status not in RETRYABLE or attempt == 2:
                raise AcquisitionError("FRED HTTP status " + str(status)) from None
        except (error.URLError, TimeoutError, OSError):
            if attempt == 2:
                raise AcquisitionError("FRED connection failed") from None
        except (ValueError, UnicodeError):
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
    if value != ".":
        try:
            if len(value) > 64 or not Decimal(value).is_finite():
                raise InvalidOperation
        except InvalidOperation:
            raise AcquisitionError("invalid numeric observation") from None
    return dict(row)


def collect(key, *, start=START, end=END, get=fetch):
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
    while total is None or len(rows) < total:
        payload = get("series/observations", {**params, "offset": len(rows)}, key)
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
            "schema_version": 1,
            "source": "FRED/ALFRED",
            "endpoint": BASE + "series/observations",
            "series_id": SERIES,
            "query": params,
            "retrieved_utc": datetime.now(timezone.utc).isoformat(),
            "partition": "development_qualification_only",
            "licensing_status": "pending",
            "timestamp_precision": "date_only",
            "publication_timestamp": None,
            "availability_timestamp": None,
            "intraday_eligible": False,
            "research_accepted": False,
            "rows": len(rows),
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
    root = Path("data/macro_staging").resolve()
    if not args.output.resolve().is_relative_to(root) or args.output.suffix != ".json":
        p.error("output must be a JSON file within data/macro_staging")
    if args.output.exists():
        p.error("output exists")
    try:
        bundle = collect(os.environ.get("FRED_API_KEY"), start=args.start, end=args.end)
        publish(args.output, bundle)
    except AcquisitionError as exc:
        p.error(str(exc))
    except OSError:
        p.error("local publication failed")
    print(json.dumps({k: bundle["manifest"][k] for k in (
        "series_id", "rows", "missing_values", "observations_sha256", "research_accepted"
    )}))


if __name__ == "__main__":
    main()
