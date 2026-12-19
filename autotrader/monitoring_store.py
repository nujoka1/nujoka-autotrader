"""Offline monitoring store foundation. Recovery and append are not yet exposed."""
import os
import sqlite3
import stat
from pathlib import Path
from contextlib import contextmanager, closing
from .processing_lock import lock
from .monitoring_contract import MonitoringConfig, MonitoringState
from .supervisor_interlock import persist_halt

SCHEMA = (
    """CREATE TABLE monitoring_control (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    config BLOB NOT NULL, config_sha256 TEXT NOT NULL,
                    state BLOB NOT NULL, state_sha256 TEXT NOT NULL)""",
    """CREATE TABLE monitoring_events (
                    ordinal INTEGER PRIMARY KEY CHECK(ordinal BETWEEN 1 AND 10000),
                    stream TEXT NOT NULL CHECK(stream IN ('equity','cost')),
                    sequence INTEGER NOT NULL CHECK(sequence>=0),
                    execution_id TEXT UNIQUE,
                    payload BLOB NOT NULL CHECK(length(payload) BETWEEN 1 AND 8192),
                    assessment BLOB NOT NULL CHECK(length(assessment) BETWEEN 1 AND 8192),
                    UNIQUE(stream,sequence),
                    CHECK((stream='equity' AND execution_id IS NULL) OR
                          (stream='cost' AND execution_id IS NOT NULL)))""",
)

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
                db.execute("PRAGMA user_version=2")
                db.execute(SCHEMA[0])
                db.execute(SCHEMA[1])
                state=MonitoringState.initial(config)
                db.execute("INSERT INTO monitoring_control VALUES(1,?,?,?,?)",
                           (config.canonical(),config.sha256,state.canonical(),state.sha256))
    return state


def _replay(directory, config, event=None, *, checkpoint_count=None):
    """Offline append; replay all bounded history before accepting a new event."""
    from .monitoring_event import MonitoringEvent, decode_event
    from .monitoring_transition import advance_equity, advance_cost
    from .monitoring_decode import decode_state
    from .supervisor_interlock import halt_status
    if type(config) is not MonitoringConfig or (event is not None and type(event) is not MonitoringEvent):
        raise ValueError("typed append context required")
    root=Path(directory)
    info=root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError("private owned monitoring directory required")
    with lock(root/"monitoring-owner"):
        if halt_status(root)!="persistent_halt":
            raise ValueError("missing valid halt")
        path=root/"monitoring.sqlite"
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077 or info.st_size>128*1024*1024:
            raise ValueError("invalid monitoring database")
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True,timeout=1)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA trusted_schema=OFF")
            with transaction(db):
                if db.execute("PRAGMA user_version").fetchone()!=(2,) or db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
                    raise ValueError("invalid monitoring database")
                if db.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()!=[("table","monitoring_control",SCHEMA[0]),("table","monitoring_events",SCHEMA[1])]:
                    raise ValueError("unexpected schema objects")
                rows=db.execute("SELECT id,config,config_sha256,state,state_sha256 FROM monitoring_control LIMIT 2").fetchall()
                if len(rows)!=1 or rows[0][:3]!=(1,config.canonical(),config.sha256):
                    raise ValueError("frozen configuration mismatch")
                saved=decode_state(rows[0][3],config)
                if saved.sha256!=rows[0][4]:
                    raise ValueError("checkpoint digest mismatch")
                state=MonitoringState.initial(config)
                if checkpoint_count is not None and (type(checkpoint_count) is not int or not 0<=checkpoint_count<=10000 or event is not None):
                    raise ValueError("invalid historical checkpoint")
                checkpoint=state if checkpoint_count==0 else None
                previous={}
                seen=set()
                cost_events=[]
                from .monitoring_cost_window import assess_window
                from .risk_receipt import _encode
                duplicate=False
                last_assessed=-1
                payload=event.canonical() if event is not None else None
                def advance(item):
                    nonlocal state,last_assessed
                    if item.assessed_ms<last_assessed:
                        raise ValueError("assessment clock regression")
                    prior=previous.get(item.stream)
                    if item.stream=="equity":
                        from .stand_down_baselines import DAY_MS
                        from .monitoring_rollover import RolloverEvidence, advance_rollover
                        from .stand_down_equity import assess_equity
                        if item.observation.stamp.observed_ms>=state.baseline.day_start_ms+DAY_MS:
                            state=advance_rollover(config,state,RolloverEvidence(item.observation,item.assessed_ms),previous=prior)
                            assessment=assess_equity(item.observation,state.baseline,item.assessed_ms,config.policy,previous=prior)
                            if assessment.status not in ("within_limits","breached"):
                                raise ValueError("inconclusive rollover assessment")
                        else:
                            state,assessment=advance_equity(config,state,item.observation,item.assessed_ms,previous=prior)
                        diagnostic={"status":assessment.status,"reasons":assessment.reasons}
                    else:
                        if item.execution_id in seen:
                            raise ValueError("execution identity reused")
                        state=advance_cost(config,state,item.observation,item.assessed_ms,previous=prior)
                        seen.add(item.execution_id)
                        cost_events.append(item)
                        window=assess_window(config,tuple(cost_events),item.assessed_ms)
                        diagnostic={"status":window.status,"sample_count":window.sample_count,"total_units":window.total_units,"cost_numerator":window.total_cost.numerator,"cost_denominator":window.total_cost.denominator}
                    previous[item.stream]=item.observation
                    last_assessed=item.assessed_ms
                    return _encode(diagnostic)
                for ordinal,stream,sequence,execution_id,raw,diagnostic in db.execute("SELECT ordinal,stream,sequence,execution_id,payload,assessment FROM monitoring_events ORDER BY ordinal LIMIT 10001"):
                    item=decode_event(raw)
                    if ordinal!=state.event_count+1 or (stream,sequence,execution_id)!=(item.stream,item.sequence,item.execution_id):
                        raise ValueError("event index mismatch")
                    if advance(item)!=diagnostic:
                        raise ValueError("assessment replay mismatch")
                    if ordinal==checkpoint_count:
                        checkpoint=state
                    if event is not None and (stream,sequence)==(event.stream,event.sequence):
                        if raw!=payload:
                            raise ValueError("sequence conflict")
                        duplicate=True
                if state!=saved:
                    raise ValueError("replay checkpoint mismatch")
                if checkpoint_count is not None:
                    if checkpoint is None:
                        raise ValueError("historical checkpoint unavailable")
                    return checkpoint,state
                if event is None:
                    return state,"recovered_halted"
                if duplicate:
                    return state,"duplicate"
                diagnostic=advance(event)
                db.execute("INSERT INTO monitoring_events VALUES(?,?,?,?,?,?)",
                           (state.event_count,event.stream,event.sequence,event.execution_id,payload,diagnostic))
                db.execute("UPDATE monitoring_control SET state=?,state_sha256=? WHERE id=1",
                           (state.canonical(),state.sha256))
                return state,"appended"


def append(directory, config, event):
    from .monitoring_event import MonitoringEvent
    if type(event) is not MonitoringEvent:
        raise ValueError("typed event required")
    return _replay(directory,config,event)

def recover(directory, config):
    """Verify existing history without creating a database or advancing state."""
    return _replay(directory,config)


def recover_checkpoint(directory,config,event_count):
    """Verify full history and return historical and current states under one lock."""
    if type(event_count) is not int or not 0<=event_count<=10000:
        raise ValueError("invalid checkpoint count")
    return _replay(directory,config,checkpoint_count=event_count)
