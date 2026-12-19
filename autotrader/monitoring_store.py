"""Offline monitoring store foundation. Recovery and append are not yet exposed."""
import os
import sqlite3
import stat
from pathlib import Path
from contextlib import contextmanager, closing
from .processing_lock import lock
from .monitoring_contract import MonitoringConfig, MonitoringState
from .supervisor_interlock import persist_halt

@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise

def initialize(directory, config):
    if type(config) is not MonitoringConfig:
        raise ValueError("typed monitoring configuration required")
    root=Path(directory)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    info=root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError("private owned monitoring directory required")
    persist_halt(root,"offline_monitoring_initialization")
    path=root/"monitoring.sqlite"
    with lock(root/"monitoring-owner"):
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        os.close(fd)
        # A failed initialization leaves evidence in place; never silently retry.
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True,timeout=1)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA journal_mode=DELETE")
            with transaction(db):
                db.execute("PRAGMA user_version=1")
                db.execute("""CREATE TABLE monitoring_control (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    config BLOB NOT NULL, config_sha256 TEXT NOT NULL,
                    state BLOB NOT NULL, state_sha256 TEXT NOT NULL)""")
                db.execute("""CREATE TABLE monitoring_events (
                    ordinal INTEGER PRIMARY KEY CHECK(ordinal BETWEEN 1 AND 10000),
                    stream TEXT NOT NULL CHECK(stream IN ('equity','cost')),
                    sequence INTEGER NOT NULL CHECK(sequence>=0),
                    execution_id TEXT UNIQUE,
                    payload BLOB NOT NULL CHECK(length(payload) BETWEEN 1 AND 8192),
                    UNIQUE(stream,sequence),
                    CHECK((stream='equity' AND execution_id IS NULL) OR
                          (stream='cost' AND execution_id IS NOT NULL)))""")
                state=MonitoringState.initial(config)
                db.execute("INSERT INTO monitoring_control VALUES(1,?,?,?,?)",
                           (config.canonical(),config.sha256,state.canonical(),state.sha256))
    return state
