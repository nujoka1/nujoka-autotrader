"""Isolated synthetic ledger extension; never open a legacy database."""
import sqlite3
import json
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from .execution_intent import ExecutionIntent
from .execution_events import Exposure, ExecutionEvent, reduce_event


def encode(value):
    return json.dumps(asdict(value),sort_keys=True,separators=(",",":"),allow_nan=False)


class FixtureStore:
    def __init__(self,path,*,recover=False):
        if type(recover) is not bool:
            raise ValueError("invalid recovery flag")
        if recover:
            self._recover(path)
            return
        # Fresh dedicated database only in this increment; recovery is separate.
        with Path(path).open("xb"):
            pass
        self.db=sqlite3.connect(path,isolation_level=None,timeout=5)
        try:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            with self.transaction():
                self.db.execute("CREATE TABLE fixture_execution_v1 (id INTEGER PRIMARY KEY CHECK(id=1), halted INTEGER NOT NULL CHECK(halted IN (0,1)), state TEXT)")
                self.db.execute("INSERT INTO fixture_execution_v1 VALUES(1,0,NULL)")
                self.db.execute("CREATE TABLE fixture_rejections (seq INTEGER PRIMARY KEY, payload TEXT NOT NULL, reason TEXT NOT NULL)")
                self.db.execute("CREATE TABLE fixture_events (seq INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)")
        except BaseException:
            self.db.close()
            raise

    def _recover(self,path):
        p=Path(path)
        if p.is_symlink() or not p.is_file():
            raise ValueError("existing regular fixture database required")
        self.db=sqlite3.connect(p.resolve().as_uri()+"?mode=rw",uri=True,
                                isolation_level=None,timeout=5)
        try:
            self.db.execute("PRAGMA synchronous=FULL")
            with self.transaction():
                tables={r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if tables!={"fixture_execution_v1","fixture_events","fixture_rejections"}:
                    raise ValueError("incompatible fixture schema")
                if self.db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
                    raise ValueError("database integrity failure")
                self.db.execute("UPDATE fixture_execution_v1 SET halted=1 WHERE id=1")
            # Halt is committed before attempting reconstruction.
            with self.transaction():
                saved=self.state()
                rows=self.db.execute("SELECT event_id,payload FROM fixture_events ORDER BY seq")
                if saved is None:
                    if rows.fetchone() is not None:
                        raise ValueError("events without intent")
                    return
                replay=Exposure(saved.intent)
                for event_id,payload in rows:
                    event=ExecutionEvent(**json.loads(payload))
                    if event.event_id!=event_id or encode(event)!=payload:
                        raise ValueError("event identity or encoding mismatch")
                    replay=reduce_event(replay,event)
                if replace(replay,halted=True)!=saved:
                    raise ValueError("exposure replay mismatch")
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    def begin(self,intent):
        if type(intent) is not ExecutionIntent:
            raise ValueError("typed intent required")
        with self.transaction():
            halted,state=self.db.execute("SELECT halted,state FROM fixture_execution_v1 WHERE id=1").fetchone()
            if halted or state is not None:
                raise ValueError("halted or intent already exists")
            self.db.execute("UPDATE fixture_execution_v1 SET state=? WHERE id=1",(encode(Exposure(intent)),))

    def state(self):
        halted,raw=self.db.execute("SELECT halted,state FROM fixture_execution_v1 WHERE id=1").fetchone()
        if raw is None:
            return None
        data=json.loads(raw)
        data["intent"]=ExecutionIntent(**data["intent"])
        return replace(Exposure(**data),halted=bool(halted) or data["halted"])

    def apply(self,event):
        if type(event) is not ExecutionEvent:
            raise ValueError("typed event required")
        payload=encode(event)
        with self.transaction():
            old=self.db.execute("SELECT payload FROM fixture_events WHERE event_id=?",(event.event_id,)).fetchone()
            if old:
                if old[0]==payload:
                    return "duplicate"
                self.db.execute("UPDATE fixture_execution_v1 SET halted=1 WHERE id=1")
                self.db.execute("INSERT INTO fixture_rejections(payload,reason) VALUES(?,?)",(payload,"conflict"))
                return "conflict_halted"
            try:
                next_state=reduce_event(self.state(),event)
            except ValueError:
                self.db.execute("UPDATE fixture_execution_v1 SET halted=1 WHERE id=1")
                self.db.execute("INSERT INTO fixture_rejections(payload,reason) VALUES(?,?)",(payload,"invalid_transition"))
                return "invalid_halted"
            self.db.execute("INSERT INTO fixture_events(event_id,payload) VALUES(?,?)",(event.event_id,payload))
            self.db.execute("UPDATE fixture_execution_v1 SET state=?,halted=MAX(halted,?) WHERE id=1",(encode(next_state),int(next_state.halted)))
            return "applied"

    def close(self):
        self.db.close()
