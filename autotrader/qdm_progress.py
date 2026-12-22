"""Durable per-run acquisition diagnostics; receipts never authorize cache reuse."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile


EVENTS = frozenset((
    "run_started", "registry_started", "registry_verified", "partition_started",
    "update_started", "update_completed", "timezone_verified",
    "export_started", "export_completed", "validated", "published",
    "reused", "partition_completed", "run_completed", "run_failed",
))


class ProgressJournal:
    def __init__(self, directory, jobs):
        fd, name = tempfile.mkstemp(prefix="acquisition-", suffix=".sqlite", dir=directory)
        os.close(fd)
        self.path = Path(name)
        self.db = sqlite3.connect(self.path, isolation_level=None)
        try:
            self.db.execute("PRAGMA journal_mode=DELETE")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("PRAGMA user_version=1")
            self.db.execute("CREATE TABLE scope (id INTEGER PRIMARY KEY CHECK(id=1), jobs TEXT NOT NULL)")
            self.db.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY, utc TEXT NOT NULL, event TEXT NOT NULL, symbol TEXT, month TEXT, detail TEXT)")
            scope = [(s, str(a), str(b)) for s, a, b in jobs]
            self.db.execute("INSERT INTO scope VALUES(1,?)", (json.dumps(scope),))
            self.db.execute("COMMIT")
            dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)
        except BaseException:
            self.db.close()
            raise

    def record(self, event, *, symbol=None, month=None, detail=None):
        if event not in EVENTS:
            raise ValueError("unknown acquisition phase")
        if (symbol is None) != (month is None):
            raise ValueError("incomplete phase identity")
        if detail is not None and (type(detail) is not str or len(detail) > 128):
            raise ValueError("invalid diagnostic detail")
        self.db.execute("INSERT INTO events(utc,event,symbol,month,detail) VALUES(?,?,?,?,?)",
                        (datetime.now(timezone.utc).isoformat(), event, symbol,
                         str(month) if month is not None else None, detail))

    def close(self):
        self.db.close()


def inspect(path):
    """Read a stable journal. A crash may leave an unavailable hot journal."""
    path = Path(os.path.abspath(path))
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("regular journal required")
    db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if (db.execute("PRAGMA user_version").fetchone() != (1,)
                or db.execute("PRAGMA quick_check").fetchall() != [("ok",)]):
            raise ValueError("invalid journal")
        scope = json.loads(db.execute("SELECT jobs FROM scope WHERE id=1").fetchone()[0])
        events = [{"seq": seq, "utc": utc, "event": event, "symbol": symbol,
                   "month": month, "detail": detail}
                  for seq, utc, event, symbol, month, detail in db.execute(
                      "SELECT seq,utc,event,symbol,month,detail FROM events ORDER BY seq")]
        for i, row in enumerate(events, 1):
            if row["seq"] != i or row["event"] not in EVENTS:
                raise ValueError("invalid event sequence")
        last = events[-1]["event"] if events else None
        if events and events[0]["event"] != "run_started":
            raise ValueError("missing run start")
        if any(row["event"] in ("run_completed", "run_failed") for row in events[:-1]):
            raise ValueError("events after terminal receipt")
        completed = [(row["symbol"], row["month"]) for row in events
                     if row["event"] == "partition_completed"]
        expected = [(s, first) for s, first, _ in scope]
        if completed != expected[:len(completed)] or (last == "run_completed" and completed != expected):
            raise ValueError("partition completion mismatch")
        return {"scope": scope, "events": events,
                "status": "completed" if last == "run_completed" else
                          "failed" if last == "run_failed" else "incomplete_or_running",
                "cache_reuse_authorized": False, "research_accepted": False}
    finally:
        db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal", type=Path)
    a = p.parse_args()
    print(json.dumps(inspect(a.journal), indent=2))


if __name__ == "__main__":
    main()
