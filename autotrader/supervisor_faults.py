"""Bounded offline fault history, separate from the permanent halt latch."""
import sqlite3
import os
import stat
import json
from pathlib import Path
from contextlib import closing
from .supervisor_health import Clock, Health

def record_fault(directory, clock, health):
    if type(clock) is not Clock or type(health) is not Health or health.healthy:
        raise ValueError("typed unhealthy observation required")
    if not health.reasons or len(health.reasons)>16 or any(
        type(r) is not str or not 1<=len(r)<=128 for r in health.reasons):
        raise ValueError("invalid fault reasons")
    if type(health.healthy) is not bool or type(health.reconciliation_required) is not bool or type(health.reasons) is not tuple:
        raise ValueError("invalid health contract")
    root=Path(directory)
    info=root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError("private owned fault directory required")
    path=root/"faults.sqlite"
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:
            raise ValueError("private regular fault database required")
    finally:
        os.close(fd)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True,timeout=1)) as db:
        db.execute("PRAGMA synchronous=FULL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            objects=db.execute("SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
            if objects not in ([],[("table","faults")]):
                raise ValueError("unexpected fault database objects")
            if db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
                raise ValueError("fault database integrity failure")
            db.execute("""CREATE TABLE IF NOT EXISTS faults (
                seq INTEGER PRIMARY KEY, boot TEXT NOT NULL,
                monotonic_ms INTEGER NOT NULL, utc_ms INTEGER NOT NULL,
                reasons TEXT NOT NULL, reconcile INTEGER NOT NULL)""")
            columns=db.execute("PRAGMA table_info(faults)").fetchall()
            if [(r[1],r[2],r[3],r[5]) for r in columns]!=[("seq","INTEGER",0,1),("boot","TEXT",1,0),("monotonic_ms","INTEGER",1,0),("utc_ms","INTEGER",1,0),("reasons","TEXT",1,0),("reconcile","INTEGER",1,0)]:
                raise ValueError("invalid fault schema")
            if db.execute("SELECT COUNT(*) FROM faults").fetchone()[0]>=10000:
                raise ValueError("fault history capacity exhausted")
            db.execute("INSERT INTO faults(boot,monotonic_ms,utc_ms,reasons,reconcile) VALUES(?,?,?,?,?)",
                       (clock.boot,clock.monotonic_ms,clock.utc_ms,
                        json.dumps(health.reasons),int(health.reconciliation_required)))
