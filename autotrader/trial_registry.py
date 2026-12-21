"""Append-only development trial receipts; not independent authorization."""
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from .development_boundary import START, END, guard_root
from .experiment_registry import canonical, digest, identity

VERSION = 1
APPROVED_STORE_NAME = "synthetic-approved.sqlite3"
TRIALS = """CREATE TABLE trials (
    id TEXT NOT NULL PRIMARY KEY, attempt TEXT UNIQUE NOT NULL,
    start TEXT NOT NULL, end TEXT NOT NULL, registered_utc TEXT NOT NULL,
    spec TEXT NOT NULL
)"""
OUTCOMES = """CREATE TABLE outcomes (
    id TEXT NOT NULL PRIMARY KEY REFERENCES trials(id),
    status TEXT NOT NULL CHECK(status IN ('completed','failed','aborted')),
    evidence TEXT NOT NULL, finished_utc TEXT NOT NULL
)"""
TRIGGERS = tuple(
    (f"{table}_no_{operation.lower()}",
     f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
     "BEGIN SELECT RAISE(ABORT, 'append-only trial store'); END")
    for table in ("trials", "outcomes") for operation in ("UPDATE", "DELETE")
) + (
    ("trials_no_replacement",
     "CREATE TRIGGER trials_no_replacement BEFORE INSERT ON trials "
     "WHEN EXISTS (SELECT 1 FROM trials WHERE id=NEW.id OR attempt=NEW.attempt) "
     "BEGIN SELECT RAISE(ABORT, 'duplicate trial attempt'); END"),
    ("outcomes_no_replacement",
     "CREATE TRIGGER outcomes_no_replacement BEFORE INSERT ON outcomes "
     "WHEN EXISTS (SELECT 1 FROM outcomes WHERE id=NEW.id) OR "
     "NOT EXISTS (SELECT 1 FROM trials WHERE id=NEW.id) "
     "BEGIN SELECT RAISE(ABORT, 'duplicate or unknown trial outcome'); END"),
)
SCHEMA = (("table", "trials", TRIALS), ("table", "outcomes", OUTCOMES),
          *(("trigger", name, sql) for name, sql in TRIGGERS))


def _day(value):
    if not isinstance(value, str):
        raise ValueError("canonical ISO date required")
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("canonical ISO date required")
    return day


def _interval(start, end):
    if not START <= _day(start) < _day(end) <= END:
        raise ValueError("outside development period")


def validate_spec(spec):
    required = {"attempt", "hypothesis", "candidate", "config_sha256",
                "implementation_sha256", "protocol_sha256", "start", "end"}
    if not isinstance(spec, dict) or set(spec) not in (required, required | {"binding"}):
        raise ValueError("invalid trial schema")
    spec = dict(spec)
    for key in ("attempt", "hypothesis", "candidate"):
        value = spec[key]
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError("invalid trial identity")
    for key in ("config_sha256", "implementation_sha256", "protocol_sha256"):
        digest(spec[key])
    _interval(spec["start"], spec["end"])
    if "binding" in spec:
        from .trial_binding import validate_binding
        validate_binding(spec)
        # Detach nested values from caller-owned mutable dictionaries.
        spec = json.loads(canonical(spec))
    return spec


def guard_trial_db(db):
    """Check the database and sidecar paths, preserving supported local filenames."""
    db = Path(db)
    if (db.suffix not in (".db", ".sqlite", ".sqlite3")
            or re.match(r"^[0-9]{4}-[0-9]{2}(?:[._-]|$)", db.name)):
        raise ValueError("invalid trial database filename")
    names = (db.name, db.name+"-journal", db.name+"-wal", db.name+"-shm")
    return guard_root(db.parent, names) / db.name


def _reserve(db):
    # Reserve new databases exclusively and owner-only; never truncate an old
    # store or silently initialize an existing empty/legacy file.
    try:
        fd = os.open(db, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except FileExistsError:
        return False
    os.close(fd)
    return True


def _connect(db, *, readonly=False):
    db = guard_trial_db(db)
    mode = "ro" if readonly else "rw"
    return sqlite3.connect(db.as_uri()+"?mode="+mode, uri=True, isolation_level=None)


def _schema(conn, *, initialize=False):
    if initialize:
        if conn.execute("PRAGMA user_version").fetchone()[0] != 0 or conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name NOT GLOB 'sqlite_*' LIMIT 1").fetchone():
            raise ValueError("new trial database is not empty")
        for _, _, sql in SCHEMA:
            conn.execute(sql)
        conn.execute(f"PRAGMA user_version={VERSION}")
    if conn.execute("PRAGMA user_version").fetchone()[0] != VERSION:
        raise ValueError("legacy or unknown trial schema; new reviewed store required")
    existing = set(conn.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'"))
    if existing != set(SCHEMA):
        raise ValueError("trial store schema or append-only guards changed")


def _admit_metadata(conn):
    # Inspect receipt metadata only, before decoding any trial spec.
    for trial, attempt, start, end, registered in conn.execute(
            "SELECT id,attempt,start,end,registered_utc FROM trials"):
        _interval(start, end)
        digest(trial)
        if not isinstance(attempt, str) or not attempt or attempt != attempt.strip():
            raise ValueError("invalid stored attempt identity")
        _timestamp(registered)
    if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("orphan trial outcome")
    for status, evidence, finished, registered in conn.execute(
            "SELECT o.status,o.evidence,o.finished_utc,t.registered_utc "
            "FROM outcomes o JOIN trials t ON t.id=o.id"):
        if status not in ("completed", "failed", "aborted"):
            raise ValueError("invalid stored terminal status")
        digest(evidence)
        if _timestamp(finished) < _timestamp(registered):
            raise ValueError("stored outcome precedes registration")


def _checked_row(row):
    trial, attempt, start, end, registered, encoded = row
    spec = validate_spec(json.loads(encoded))
    if (identity(spec) != trial or canonical(spec) != encoded or spec["attempt"] != attempt
            or spec["start"] != start or spec["end"] != end):
        raise ValueError("trial receipt identity mismatch")
    digest(trial)
    _timestamp(registered)
    return spec


def _timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timezone.utc.utcoffset(stamp) or stamp.isoformat() != value:
        raise ValueError("invalid trial UTC timestamp")
    return stamp


def _now():
    return datetime.now(timezone.utc).isoformat()


def _begin_write(conn):
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("BEGIN IMMEDIATE")


def register_trial(db, spec):
    """Reserve a unique attempt before executing it, using a versioned store."""
    spec = validate_spec(spec)
    trial = identity(spec)
    db = guard_trial_db(db)
    if db.name == APPROVED_STORE_NAME:
        raise ValueError("dedicated approved store requires signed runner")
    created = _reserve(db)
    with closing(_connect(db)) as conn:
        _begin_write(conn)
        with conn:
            _schema(conn, initialize=created)
            _admit_metadata(conn)
            conn.execute("INSERT INTO trials (id,attempt,start,end,registered_utc,spec) VALUES (?,?,?,?,?,?)",
                         (trial, spec["attempt"], spec["start"], spec["end"], _now(), canonical(spec)))
    return trial


def finish_trial(db, trial, status, evidence_sha256):
    """Append a single terminal outcome without opening/creating an unknown store."""
    digest(trial)
    digest(evidence_sha256)
    if status not in ("completed", "failed", "aborted"):
        raise ValueError("invalid terminal status")
    db = guard_trial_db(db)
    if db.name == APPROVED_STORE_NAME:
        raise ValueError("dedicated approved store requires signed runner")
    with closing(_connect(db)) as conn:
        _begin_write(conn)
        with conn:
            _schema(conn)
            _admit_metadata(conn)
            row = conn.execute("SELECT id,attempt,start,end,registered_utc,spec FROM trials WHERE id=?",
                               (trial,)).fetchone()
            if row is None:
                raise sqlite3.IntegrityError("unknown trial")
            spec = _checked_row(row)
            if "binding" in spec and status == "completed":
                from .trial_binding import verify_bound_report
                verify_bound_report(db, trial, spec, evidence_sha256)
            finished = _now()
            if _timestamp(finished) < _timestamp(row[4]):
                raise ValueError("trial clock moved backwards; review required")
            conn.execute("INSERT INTO outcomes (id,status,evidence,finished_utc) VALUES (?,?,?,?)",
                         (trial, status, evidence_sha256, finished))


def list_pending_trials(db):
    """Return verified pending receipt metadata; never rerun or repair an attempt."""
    with closing(_connect(db, readonly=True)) as conn:
        conn.execute("BEGIN")
        with conn:
            _schema(conn)
            _admit_metadata(conn)
            pending = []
            for row in conn.execute(
                    "SELECT t.id,t.attempt,t.start,t.end,t.registered_utc,t.spec "
                    "FROM trials t LEFT JOIN outcomes o ON t.id=o.id WHERE o.id IS NULL ORDER BY t.id"):
                _checked_row(row)
                trial, attempt, start, end, registered, _ = row
                pending.append({"trial": trial, "attempt": attempt, "start": start,
                                "end": end, "registered_utc": registered})
            return pending


def read_trial(db, trial):
    """Read a checked receipt and optional outcome from one read-only snapshot."""
    digest(trial)
    with closing(_connect(db, readonly=True)) as conn:
        conn.execute("BEGIN")
        with conn:
            _schema(conn)
            _admit_metadata(conn)
            row = conn.execute("SELECT id,attempt,start,end,registered_utc,spec FROM trials WHERE id=?",
                               (trial,)).fetchone()
            if row is None:
                raise ValueError("unknown trial")
            spec = _checked_row(row)
            outcome = conn.execute("SELECT status,evidence,finished_utc FROM outcomes WHERE id=?",
                                   (trial,)).fetchone()
            return spec, (dict(zip(("status", "evidence", "finished_utc"), outcome))
                          if outcome is not None else None)


def inspect_attempt(db, attempt):
    """Read an exact attempt snapshot; never create a missing database."""
    if not isinstance(attempt, str) or not attempt or attempt != attempt.strip():
        raise ValueError("invalid attempt identity")
    db = guard_trial_db(db)
    if not db.exists():
        return None
    with closing(_connect(db, readonly=True)) as conn:
        conn.execute("BEGIN")
        with conn:
            _schema(conn)
            _admit_metadata(conn)
            row = conn.execute(
                "SELECT id,attempt,start,end,registered_utc,spec FROM trials WHERE attempt=?",
                (attempt,)).fetchone()
            if row is None:
                return None
            _checked_row(row)
            outcome = conn.execute("SELECT status,evidence,finished_utc FROM outcomes WHERE id=?",
                                   (row[0],)).fetchone()
            return {"trial": row[0], "attempt": row[1], "start": row[2], "end": row[3],
                    "registered_utc": row[4], "outcome": (
                        dict(zip(("status", "evidence", "finished_utc"), outcome))
                        if outcome is not None else None)}
