"""Bounded offline fault history, separate from the permanent halt latch."""
import sqlite3
from pathlib import Path
from contextlib import closing
from .supervisor_health import Clock, Health

def record_fault(directory, clock, health):
    if type(clock) is not Clock or type(health) is not Health or health.healthy:
        raise ValueError("typed unhealthy observation required")
    if not health.reasons or len(health.reasons)>16 or any(
        type(r) is not str or not 1<=len(r)<=128 for r in health.reasons):
        raise ValueError("invalid fault reasons")
    with closing(sqlite3.connect(Path(directory)/"faults.sqlite",timeout=1)) as db:
        db.execute("PRAGMA synchronous=FULL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS faults (
                seq INTEGER PRIMARY KEY, boot TEXT NOT NULL,
                monotonic_ms INTEGER NOT NULL, utc_ms INTEGER NOT NULL,
                reasons TEXT NOT NULL, reconcile INTEGER NOT NULL)""")
            if db.execute("SELECT COUNT(*) FROM faults").fetchone()[0]>=10000:
                raise ValueError("fault history capacity exhausted")
            import json
            db.execute("INSERT INTO faults(boot,monotonic_ms,utc_ms,reasons,reconcile) VALUES(?,?,?,?,?)",
                       (clock.boot,clock.monotonic_ms,clock.utc_ms,
                        json.dumps(health.reasons),int(health.reconciliation_required)))
