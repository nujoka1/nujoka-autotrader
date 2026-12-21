"""Append-only offline experiment receipts for scheduler-owned report roots."""
import argparse
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from .experiments import configs, summary
from .development_boundary import START, END, development_month, parse_month, guard_root, guard_report

NAME = "experiment-registry.sqlite3"
SCHEMA = """CREATE TABLE IF NOT EXISTS runs (
    month TEXT NOT NULL,
    candidate TEXT NOT NULL,
    run_id TEXT NOT NULL UNIQUE,
    record TEXT NOT NULL,
    PRIMARY KEY (month, candidate)
)"""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def identity(value):
    return sha256(canonical(value).encode("utf-8"))


def digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("invalid experiment digest")
    return value


def validate_receipts(receipts):
    """Reject malformed or nondevelopment index keys before report access."""
    if not isinstance(receipts, dict):
        raise ValueError("invalid scheduler receipts")
    for month, value in receipts.items():
        parse_month(month)
        digest(value)
    return receipts


def guard_registry(db):
    """Admit the canonical database and SQLite sidecars without following aliases."""
    if not isinstance(db, Path) or db.name != NAME:
        raise ValueError("invalid experiment registry filename")
    return guard_root(db.parent, (NAME, NAME+"-journal", NAME+"-wal", NAME+"-shm")) / NAME


def _development_keys():
    first = START
    while first < END:
        yield first.strftime("%Y-%m")
        first = first.replace(year=first.year+1, month=1) if first.month == 12 else first.replace(month=first.month+1)


def _admit_registry_months(conn):
    # Inspect only month keys inside the same transaction as record selection.
    # Do not select any record JSON when the registry contains a nondevelopment key.
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='runs'").fetchone() is None:
        raise ValueError("invalid experiment registry table")
    keys = tuple(_development_keys())
    placeholders = ",".join("?" for _ in keys)
    if conn.execute(
            "SELECT 1 FROM runs WHERE typeof(month) != 'text' "
            "OR month COLLATE BINARY NOT IN ("+placeholders+") LIMIT 1", keys).fetchone() is not None:
        raise ValueError("registry contains invalid or nondevelopment month keys")


def _records(path, month, implementation, expected_digest):
    start, end = development_month(parse_month(month))
    if not isinstance(path, Path) or path.name != month + ".json":
        raise ValueError("invalid experiment report month")
    expected_digest = digest(expected_digest)
    implementation = digest(implementation)
    data = guard_report(path.parent, start).read_bytes()
    if sha256(data) != expected_digest:
        raise ValueError("experiment report checksum mismatch")
    report = json.loads(data)
    evidence = report["evidence"]
    if (evidence["protocol"] != "processing_v1" or evidence["month"] != month.replace("-", "/")
            or evidence["experiment"] is not True or evidence["research_accepted"] is not False
            or evidence["calendar_reconciled"] is not False or type(evidence["ticks"]) is not int
            or evidence["ticks"] <= 0):
        raise ValueError("invalid experiment evidence")
    frozen = configs()
    if report["reports"].keys() != frozen.keys() or report["summary"].keys() != frozen.keys():
        raise ValueError("experiment candidate set mismatch")
    rows = []
    for candidate, (lookback, stop, target, costs, regime, direction) in sorted(frozen.items()):
        item = report["reports"][candidate]
        spec = {
            "strategy": "m15_mid_breakout_regime_v1" if regime else "m15_mid_breakout_v1",
            "lookback": lookback, "stop_points": stop, "target_points": target,
            "costs": asdict(costs), "regime_filter": regime, "direction": direction,
        }
        if any(canonical(item[k]) != canonical(v) for k, v in spec.items()):
            raise ValueError("experiment configuration mismatch: " + candidate)
        if (item["start"] != start.isoformat() or item["end_inclusive"] != end.isoformat()
                or type(item["ticks"]) is not int or item["ticks"] != evidence["ticks"]
                or item["tick_sha256"] != evidence["tick_sha256"]
                or any(item[k] is not False for k in
                       ("research_accepted", "calendar_reconciled", "capital_accounting"))):
            raise ValueError("experiment partition mismatch: " + candidate)
        metrics = summary(item)
        if canonical(metrics) != canonical(report["summary"][candidate]):
            raise ValueError("experiment summary mismatch: " + candidate)
        provenance = {
            "symbol": "EURUSD", "timezone": "UTC", "start": item["start"],
            "end_inclusive": item["end_inclusive"], "ticks": item["ticks"],
            "raw_sha256": digest(evidence["raw_sha256"]),
            "tick_sha256": digest(item["tick_sha256"]),
            "candle_sha256": digest(item["candle_sha256"]),
            "candle_manifest_sha256": digest(evidence["candle_manifest_sha256"]),
        }
        config_sha = identity(spec)
        experiment_id = identity({"candidate": candidate, "config_sha256": config_sha})
        run = {"schema_version": 1, "experiment_id": experiment_id,
               "implementation_sha256": implementation, "dataset": provenance}
        run_id = identity(run)
        record = {
            **run, "run_id": run_id, "month": month, "candidate": candidate,
            "config_sha256": config_sha, "configuration": spec,
            "report_sha256": expected_digest, "result_sha256": identity(item["result"]),
            "metrics": metrics, "validation_stage": "development",
            "research_accepted": False, "calendar_reconciled": False,
            "capital_accounting": False,
        }
        rows.append((month, candidate, run_id, canonical(record)))
    return rows


def register(path, month, implementation, report_sha, *, audit=False):
    """Create all receipts in one transaction, or check an existing exact match."""
    parse_month(month)
    if not isinstance(path, Path) or path.name != month + ".json":
        raise ValueError("invalid experiment report month")
    db = guard_registry(path.parent / NAME)
    rows = _records(path, month, implementation, report_sha)
    db = guard_registry(db)
    target = db.as_uri() + "?mode=ro" if audit else str(db)
    with closing(sqlite3.connect(target, uri=audit, isolation_level=None)) as conn:
        conn.execute("BEGIN" if audit else "BEGIN IMMEDIATE")
        with conn:
            if not audit:
                conn.execute(SCHEMA)
            _admit_registry_months(conn)
            present = conn.execute(
                "SELECT month, candidate, run_id, record FROM runs "
                "WHERE month = ? ORDER BY candidate", (month,)
            ).fetchall()
            if present or audit:
                if present != rows:
                    raise ValueError("experiment registry mismatch: " + month)
                return 0
            conn.executemany("INSERT INTO runs VALUES (?, ?, ?, ?)", rows)
    return len(rows)


def list_records(db):
    """Read registered development results from a single read-only snapshot."""
    db = guard_registry(db)
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, isolation_level=None)) as conn:
        conn.execute("BEGIN")
        with conn:
            _admit_registry_months(conn)
            result = []
            for month, candidate, run_id, encoded in conn.execute(
                    "SELECT month, candidate, run_id, record FROM runs ORDER BY month, candidate"):
                item = json.loads(encoded)
                first, last = development_month(parse_month(month))
                dataset = item.get("dataset", {}) if isinstance(item, dict) else {}
                if (not isinstance(item, dict) or not isinstance(dataset, dict)
                        or item.get("month") != month or item.get("candidate") != candidate
                        or item.get("run_id") != run_id
                        or item.get("validation_stage") != "development"
                        or item.get("research_accepted") is not False
                        or dataset.get("start") != first.isoformat()
                        or dataset.get("end_inclusive") != last.isoformat()):
                    raise ValueError("registry record month or provenance mismatch")
                result.append(item)
            return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="research report root")
    args = parser.parse_args()
    for record in list_records(args.output / NAME):
        print(canonical(record))


if __name__ == "__main__":
    main()
