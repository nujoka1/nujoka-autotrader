"""Durable offline reservation and simulated lifecycle ledger.
No network, broker adapter, or real order dispatch.
"""
import sqlite3
import json
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from .risk_gate import assess,Policy

ACTIVE=("reserved","unknown","simulated_open")
TRANSITIONS={
    "reserved":{"unknown","simulated_open","cancelled"},
    "unknown":{"simulated_open","cancelled"},
    "simulated_open":{"simulated_closed","unknown"},
    "cancelled":set(),"simulated_closed":set()
}

def identifier(value):
    if not isinstance(value,str) or not 1<=len(value)<=128 or not value.isascii() or not all(c.isalnum() or c in "-_." for c in value):
        raise ValueError("invalid identifier")
    return value

class Ledger:
    def __init__(self,path):
        self.db=sqlite3.connect(Path(path),timeout=5,isolation_level=None)
        try:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA foreign_keys=ON")
            with self.transaction():
                if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fixture_execution_v1'").fetchone():
                    raise ValueError("versioned fixture ledger cannot be opened by legacy writer")
                self.db.execute("CREATE TABLE IF NOT EXISTS control (id INTEGER PRIMARY KEY CHECK(id=1), halted INTEGER NOT NULL CHECK(halted IN (0,1)))")
                self.db.execute("INSERT OR IGNORE INTO control VALUES(1,1)")
                self.db.execute("CREATE TABLE IF NOT EXISTS reservations (id TEXT PRIMARY KEY, payload TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('reserved','unknown','simulated_open','cancelled','simulated_closed')))")
                self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active ON reservations((1)) WHERE state IN ('reserved','unknown','simulated_open')")
                self.db.execute("CREATE TABLE IF NOT EXISTS lifecycle (seq INTEGER PRIMARY KEY, event TEXT NOT NULL, reservation_id TEXT REFERENCES reservations(id), details TEXT NOT NULL)")
                # Every connection start disarms the ledger. No automatic resume.
                self.db.execute("UPDATE control SET halted=1 WHERE id=1")
                self.event("startup_halt",None,{})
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

    def event(self,name,order_id,details):
        self.db.execute("INSERT INTO lifecycle(event,reservation_id,details) VALUES(?,?,?)",(name,order_id,json.dumps(details,sort_keys=True,allow_nan=False)))

    def active(self):
        return self.db.execute("SELECT id,state FROM reservations WHERE state IN ('reserved','unknown','simulated_open')").fetchone()

    def halted(self):
        return bool(self.db.execute("SELECT halted FROM control WHERE id=1").fetchone()[0])

    def halt(self,reason):
        if not isinstance(reason,str) or not 1<=len(reason)<=512:
            raise ValueError("invalid reason")
        with self.transaction():
            self.db.execute("UPDATE control SET halted=1 WHERE id=1")
            self.event("halt",None,{"reason":reason})

    def arm_simulation(self):
        with self.transaction():
            if self.active():
                raise ValueError("unresolved reservation")
            self.db.execute("UPDATE control SET halted=0 WHERE id=1")
            self.event("simulation_armed",None,{})

    def reserve(self,order_id,side,snapshot,policy=Policy()):
        identifier(order_id)
        if type(side) is not int or side not in (-1,1):
            raise ValueError("invalid side")
        # Persist the complete inputs for idempotency, not just size.
        decision=assess(snapshot,policy)
        if not decision.allowed:
            raise ValueError(decision.reason)
        def encode(obj):
            return {k:str(v) if isinstance(v,Decimal) else v for k,v in vars(obj).items()}
        payload=json.dumps({"side":side,"snapshot":encode(snapshot),"policy":encode(policy),"decision":encode(decision)},sort_keys=True,allow_nan=False)
        with self.transaction():
            old=self.db.execute("SELECT payload,state FROM reservations WHERE id=?",(order_id,)).fetchone()
            if old:
                if old[0]!=payload:
                    raise ValueError("reservation identifier conflict")
                return {"state":old[1],"created":False}
            if self.halted() or self.active():
                raise ValueError("halted or exposure already reserved")
            self.db.execute("INSERT INTO reservations VALUES(?,?,'reserved')",(order_id,payload))
            self.event("reserved",order_id,{"units":str(decision.units)})
            return {"state":"reserved","created":True}

    def transition(self,order_id,state,reason):
        identifier(order_id)
        if state not in TRANSITIONS or not isinstance(reason,str) or not 1<=len(reason)<=512:
            raise ValueError("invalid transition")
        with self.transaction():
            row=self.db.execute("SELECT state FROM reservations WHERE id=?",(order_id,)).fetchone()
            if not row or state not in TRANSITIONS[row[0]]:
                raise ValueError("illegal transition")
            # Do not initiate simulated exposure while halted.
            if row[0]=="reserved" and state=="simulated_open" and self.halted():
                raise ValueError("halted")
            self.db.execute("UPDATE reservations SET state=? WHERE id=?",(state,order_id))
            if state=="unknown":
                self.db.execute("UPDATE control SET halted=1 WHERE id=1")
            self.event("transition",order_id,{"from":row[0],"to":state,"reason":reason})

    def close(self):
        self.db.close()
    def __enter__(self):
        return self
    def __exit__(self,*args):
        self.close()
