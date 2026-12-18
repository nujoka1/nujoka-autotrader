"""Collect date-only FRED vintages; qualification only."""
from datetime import datetime, timezone
import hashlib
import time
from .macro_catalogue import CATALOGUE, START, END, qualify
from .macro_acquisition import fetch, canonical, AcquisitionError, PAGE, MAX_ROWS

def collect(series_id, key, *, start=START, end=END, get=fetch, sleeper=time.sleep):
    from datetime import date
    if series_id not in CATALOGUE:
        raise AcquisitionError("unknown series")
    if type(start) is not date or type(end) is not date or not START <= start <= end <= END:
        raise AcquisitionError("invalid development window")
    params = dict(series_id=series_id, observation_start=start.isoformat(),
                  observation_end=end.isoformat(), realtime_start=start.isoformat(),
                  realtime_end=end.isoformat(), output_type=1, units="lin",
                  sort_order="asc", order_by="observation_date", limit=PAGE)
    expected = {k: v for k, v in params.items() if k != "series_id"}
    expected["file_type"] = "json"
    rows = []
    total = None
    while total is None or len(rows) < total:
        if rows:
            sleeper(1)
        payload = get("series/observations", {**params, "offset": len(rows)}, key)
        if not isinstance(payload, dict) or any(type(payload.get(k)) is not type(v) or payload[k] != v for k,v in expected.items()):
            raise AcquisitionError("response envelope mismatch")
        count, offset, page = (payload.get(k) for k in ("count", "offset", "observations"))
        if (type(count) is not int or not 1 <= count <= MAX_ROWS
            or type(offset) is not int or offset != len(rows)
            or not isinstance(page, list) or len(page) != min(PAGE, count-offset)
            or (total is not None and total != count)):
            raise AcquisitionError("pagination mismatch")
        total = count
        for item in page:
            try:
                row = qualify(series_id, item, start, end)
            except ValueError:
                raise AcquisitionError("invalid observation") from None
            if rows and row["date"] < rows[-1]["date"]:
                raise AcquisitionError("observation order mismatch")
            rows.append(row)
    rows.sort(key=lambda r: (r["date"], r["realtime_start"], r["realtime_end"]))
    for a,b in zip(rows, rows[1:]):
        if a["date"] == b["date"] and a["realtime_end"] >= b["realtime_start"]:
            raise AcquisitionError("overlapping vintage intervals")
    missing = sum(r["value"] == "." for r in rows)
    if missing == len(rows):
        raise AcquisitionError("all values missing")
    return {"manifest": {
        "schema_version": 1, "source": "FRED/ALFRED", "series_id": series_id,
        "query": {**params, "file_type": "json"}, "rows": len(rows),
        "provider_reported_count": total, "missing_values": missing,
        "retrieved_utc": datetime.now(timezone.utc).isoformat(),
        "observations_sha256": hashlib.sha256(canonical(rows)).hexdigest(),
        "timestamp_precision": "date_only", "publication_timestamp": None,
        "availability_timestamp": None, "intraday_eligible": False,
        "licensing_status": "pending", "vintage_completeness_verified": False,
        "research_accepted": False}, "observations": rows}
