"""Isolated synthetic ledger extension; never open a legacy database."""
import sqlite3
import fcntl
import os
import stat
import json
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from .execution_intent import ExecutionIntent
from .execution_events import Exposure, ExecutionEvent, reduce_event
from .fixture_reconciliation import FlatObservation, assess_flat
from .gross_reconciliation import GrossObservation, assess_gross_flat


def encode(value):
    return json.dumps(asdict(value),sort_keys=True,separators=(",",":"),allow_nan=False)


class FixtureStore:
    def __init__(self,path,*,recover=False,require_bound_receipt=False):
        if type(require_bound_receipt) is not bool:
            raise ValueError("invalid bound receipt requirement")
        self._require_bound_receipt = require_bound_receipt
        p=Path(path).absolute()
        if p.is_symlink():
            raise ValueError("symlink database forbidden")
        p=p.parent.resolve()/p.name
        lock=p.with_name(p.name+".owner.lock")
        self._owner_fd=os.open(lock,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            if not stat.S_ISREG(os.fstat(self._owner_fd).st_mode):
                raise ValueError("invalid ownership lock")
            fcntl.flock(self._owner_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self._initialize(p,recover=recover)
        except BaseException:
            os.close(self._owner_fd)
            raise

    @property
    def requires_bound_receipt(self):
        """Caller-selected receipt policy for this synthetic store."""
        return self._require_bound_receipt

    def _initialize(self,path,*,recover=False):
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
                self.db.execute("PRAGMA user_version=11" if self.requires_bound_receipt else "PRAGMA user_version=10")
                self.db.execute("CREATE TABLE fixture_execution_v1 (id INTEGER PRIMARY KEY CHECK(id=1), halted INTEGER NOT NULL CHECK(halted IN (0,1)), state TEXT, receipt_required INTEGER NOT NULL CHECK(receipt_required IN (0,1)))")
                self.db.execute("INSERT INTO fixture_execution_v1 VALUES(1,0,NULL,0)")
                self.db.execute("CREATE TABLE fixture_reconciliation (observation_id TEXT PRIMARY KEY, payload TEXT NOT NULL, outcome TEXT NOT NULL, event_seq INTEGER NOT NULL CHECK(event_seq>=0))")
                self.db.execute("CREATE TABLE fixture_gross (observation_id TEXT PRIMARY KEY, payload TEXT NOT NULL, outcome TEXT NOT NULL, event_seq INTEGER NOT NULL)")
                self.db.execute("CREATE TABLE fixture_rejections (seq INTEGER PRIMARY KEY, payload TEXT NOT NULL, reason TEXT NOT NULL)")
                self.db.execute("CREATE TABLE fixture_availability (seq INTEGER PRIMARY KEY, available_ms INTEGER NOT NULL, event_id TEXT NOT NULL, payload TEXT NOT NULL, outcome TEXT NOT NULL)")
                self.db.execute("CREATE TABLE fixture_operations (seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, available_ms INTEGER NOT NULL, payload TEXT NOT NULL, outcome TEXT NOT NULL, event_seq INTEGER NOT NULL)")
                self.db.execute("CREATE TABLE fixture_receipt (id INTEGER PRIMARY KEY CHECK(id=1), payload BLOB NOT NULL, sha256 TEXT NOT NULL)")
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
                version = self.db.execute("PRAGMA user_version").fetchone()
                if version not in ((10,), (11,)):
                    raise ValueError("unsupported fixture schema version")
                if version == (11,):
                    self._require_bound_receipt = True
                if tables!={"fixture_execution_v1","fixture_events","fixture_rejections","fixture_reconciliation","fixture_gross","fixture_receipt","fixture_availability","fixture_operations"}:
                    raise ValueError("incompatible fixture schema")
                if self.db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
                    raise ValueError("database integrity failure")
                self.db.execute("UPDATE fixture_execution_v1 SET halted=1 WHERE id=1")
            # Halt is committed before attempting reconstruction.
            with self.transaction():
                saved=self.state()
                self._verify_receipt(saved)
                self._verify_availability(saved)
                self._verify_operations(saved)
                rows=self.db.execute("SELECT seq,event_id,payload FROM fixture_events ORDER BY seq")
                checkpoints={0:Exposure(saved.intent) if saved is not None else None}
                if saved is None:
                    if rows.fetchone() is not None:
                        raise ValueError("events without intent")
                    self._verify_reconciliation(checkpoints)
                    return
                replay=Exposure(saved.intent)
                for seq,event_id,payload in rows:
                    event=ExecutionEvent(**json.loads(payload))
                    if event.event_id!=event_id or encode(event)!=payload:
                        raise ValueError("event identity or encoding mismatch")
                    replay=reduce_event(replay,event)
                    checkpoints[seq]=replay
                if replace(replay,halted=True)!=saved:
                    raise ValueError("exposure replay mismatch")
                self._verify_reconciliation(checkpoints)
        except BaseException:
            self.db.close()
            raise

    def _verify_reconciliation(self,checkpoints):
        for oid,payload,outcome,seq in self.db.execute(
                "SELECT observation_id,payload,outcome,event_seq FROM fixture_reconciliation"):
            data=json.loads(payload)
            observation=FlatObservation(**data["observation"])
            now=data["now_ms"]
            canonical=json.dumps({"observation":asdict(observation),"now_ms":now},
                                 sort_keys=True,separators=(",",":"),allow_nan=False)
            if (oid!=observation.observation_id or canonical!=payload
                    or type(now) is not int or seq not in checkpoints):
                raise ValueError("invalid reconciliation record")
            state=checkpoints[seq]
            expected=assess_flat(state,observation,now) if state is not None else "missing_intent"
            if expected!=outcome:
                raise ValueError("reconciliation replay mismatch")

        for oid,payload,outcome,seq in self.db.execute("SELECT observation_id,payload,outcome,event_seq FROM fixture_gross"):
            data=json.loads(payload)
            fields=data["inventory"]
            inventory=GrossObservation(FlatObservation(**fields["observation"]),
                                       fields["long_units"],fields["short_units"],fields["inventory_complete"])
            now=data["now_ms"]
            if (oid!=inventory.observation.observation_id or seq not in checkpoints
                    or checkpoints[seq] is None or type(now) is not int
                    or self._gross_payload(inventory,now)!=payload
                    or assess_gross_flat(checkpoints[seq],inventory,now)!=outcome):
                raise ValueError("gross reconciliation replay mismatch")

    @staticmethod
    def _gross_payload(inventory,now_ms):
        return json.dumps({"inventory":asdict(inventory),"now_ms":now_ms},
                          sort_keys=True,separators=(",",":"),allow_nan=False)

    def _record_operation(self,kind,stamp,payload,outcome):
        if self.db.execute("SELECT receipt_required FROM fixture_execution_v1 WHERE id=1").fetchone()[0]:
            seq=self.db.execute("SELECT COALESCE(MAX(seq),0) FROM fixture_events").fetchone()[0]
            self.db.execute("INSERT INTO fixture_operations(kind,available_ms,payload,outcome,event_seq) VALUES(?,?,?,?,?)",(kind,stamp,payload,outcome,seq))
        return outcome

    def _check_observation_clock(self,now_ms):
        receipt=self.db.execute("SELECT payload FROM fixture_receipt WHERE id=1").fetchone()
        if receipt is None:
            return
        admission=json.loads(receipt[0])["admission"]["asof_ms"]
        last=self.db.execute("SELECT MAX(available_ms) FROM fixture_operations").fetchone()[0]
        if now_ms<admission or (last is not None and now_ms<last):
            raise ValueError("reconciliation availability regression")

    def reconcile_gross(self,inventory,now_ms):
        if type(inventory) is not GrossObservation or type(now_ms) is not int:
            raise ValueError("typed gross reconciliation required")
        payload=self._gross_payload(inventory,now_ms)
        oid=inventory.observation.observation_id
        with self.transaction():
            self._check_observation_clock(now_ms)
            self.db.execute("UPDATE fixture_execution_v1 SET halted=1 WHERE id=1")
            old=self.db.execute("SELECT payload FROM fixture_gross WHERE observation_id=?",(oid,)).fetchone()
            if old and old[0]==payload:
                return self._record_operation("gross",now_ms,payload,"duplicate")
            state=self.state()
            if old or state is None:
                self.db.execute("INSERT INTO fixture_rejections(payload,reason) VALUES(?,?)",
                                (payload,"gross_conflict_or_missing_intent"))
                return self._record_operation("gross",now_ms,payload,"invalid_halted")
            outcome=assess_gross_flat(state,inventory,now_ms)
            seq=self.db.execute("SELECT COALESCE(MAX(seq),0) FROM fixture_events").fetchone()[0]
            self.db.execute("INSERT INTO fixture_gross VALUES(?,?,?,?)",(oid,payload,outcome,seq))
            return self._record_operation("gross",now_ms,payload,outcome)

    def _observation_after_execution(self,observed_ms,now_ms):
        """Receipt-bound evidence must postdate execution and be available as-of.

        A snapshot with the same millisecond as an execution cannot prove
        which happened first. Receiptless fixtures have no execution clock.
        Called only within the store transaction.
        """
        required=self.db.execute("SELECT receipt_required FROM fixture_execution_v1 WHERE id=1").fetchone()[0]
        if not required:
            return True
        latest_event=self.db.execute(
            "SELECT MAX(available_ms) FROM fixture_availability WHERE outcome='applied'"
        ).fetchone()[0]
        latest_operation=self.db.execute(
            "SELECT MAX(available_ms) FROM fixture_operations"
        ).fetchone()[0]
        return (type(latest_event) is int and type(latest_operation) is int
                and latest_event<observed_ms<=now_ms and latest_operation<=now_ms)

    def fresh_gross_flat(self,now_ms):
        if type(now_ms) is not int or now_ms<0:
            return False
        with self.transaction():
            state=self.state()
            if state is None or self.db.execute("SELECT 1 FROM fixture_rejections LIMIT 1").fetchone():
                return False
            seq=self.db.execute("SELECT COALESCE(MAX(seq),0) FROM fixture_events").fetchone()[0]
            # Net-only evidence cannot establish gross flatness, but contradictions veto it.
            for payload,outcome in self.db.execute("SELECT payload,outcome FROM fixture_reconciliation WHERE event_seq=?",(seq,)):
                data=json.loads(payload)
                obs=FlatObservation(**data["observation"])
                if outcome!="synthetic_flat_consistent" or assess_flat(state,obs,data["now_ms"])!=outcome:
                    return False
            latest=None
            for payload,outcome in self.db.execute("SELECT payload,outcome FROM fixture_gross WHERE event_seq=? ORDER BY rowid",(seq,)):
                data=json.loads(payload)
                f=data["inventory"]
                g=GrossObservation(FlatObservation(**f["observation"]),f["long_units"],f["short_units"],f["inventory_complete"])
                if (outcome!="synthetic_gross_flat_consistent"
                        or assess_gross_flat(state,g,data["now_ms"])!=outcome
                        or (latest is not None and g.observation.observed_ms<latest.observation.observed_ms)):
                    return False
                latest=g
            return (latest is not None
                    and self._observation_after_execution(latest.observation.observed_ms,now_ms)
                    and assess_gross_flat(state,latest,now_ms)=="synthetic_gross_flat_consistent")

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

    def _verify_operations(self,state):
        receipt=self.db.execute("SELECT payload FROM fixture_receipt WHERE id=1").fetchone()
        rows=self.db.execute("SELECT seq,kind,available_ms,payload,outcome,event_seq FROM fixture_operations ORDER BY seq")
        previous=json.loads(receipt[0])["admission"]["asof_ms"] if receipt else 0
        replay=Exposure(state.intent) if state is not None else None
        events=[]
        availability=[]
        observations={"net":{},"gross":{}}
        rejections=[]
        for expected,(seq,kind,stamp,payload,outcome,checkpoint) in enumerate(rows,1):
            if receipt is None or replay is None or seq!=expected or type(stamp) is not int or stamp<previous:
                raise ValueError("invalid operation chronology")
            previous=stamp
            if kind=="execution":
                event=ExecutionEvent(**json.loads(payload))
                if encode(event)!=payload:
                    raise ValueError("invalid execution encoding")
                old=next((p for eid,p in events if eid==event.event_id),None)
                if old is not None:
                    actual="duplicate" if old==payload else "conflict_halted"
                    if old!=payload:
                        rejections.append((payload,"conflict"))
                        replay=replace(replay,halted=True)
                else:
                    try:
                        replay=reduce_event(replay,event)
                    except ValueError:
                        actual="invalid_halted"
                        rejections.append((payload,"invalid_transition"))
                        replay=replace(replay,halted=True)
                    else:
                        actual="applied"
                        events.append((event.event_id,payload))
                availability.append((stamp,event.event_id,payload,outcome))
            elif kind in observations:
                data=json.loads(payload)
                if type(data["now_ms"]) is not int or data["now_ms"]!=stamp:
                    raise ValueError("observation clock mismatch")
                replay=replace(replay,halted=True)
                if kind=="net":
                    obs=FlatObservation(**data["observation"])
                    canonical=json.dumps({"observation":asdict(obs),"now_ms":stamp},sort_keys=True,separators=(",",":"),allow_nan=False)
                    assessed=assess_flat(replay,obs,stamp)
                    conflict="conflict_halted"
                    reason="reconciliation_conflict"
                else:
                    f=data["inventory"]
                    obs=FlatObservation(**f["observation"])
                    inventory=GrossObservation(obs,f["long_units"],f["short_units"],f["inventory_complete"])
                    canonical=self._gross_payload(inventory,stamp)
                    assessed=assess_gross_flat(replay,inventory,stamp)
                    conflict="invalid_halted"
                    reason="gross_conflict_or_missing_intent"
                if canonical!=payload:
                    raise ValueError("invalid observation encoding")
                old=observations[kind].get(obs.observation_id)
                if old is None:
                    actual=assessed
                    observations[kind][obs.observation_id]=(payload,actual,len(events))
                elif old[0]==payload:
                    actual="duplicate"
                else:
                    actual=conflict
                    rejections.append((payload,reason))
            else:
                raise ValueError("unknown operation kind")
            if actual!=outcome or checkpoint!=len(events):
                raise ValueError("operation outcome or checkpoint mismatch")
        if receipt is None:
            return
        for expected,sql in (
            (events,"SELECT event_id,payload FROM fixture_events ORDER BY seq"),
            (availability,"SELECT available_ms,event_id,payload,outcome FROM fixture_availability ORDER BY seq"),
            (rejections,"SELECT payload,reason FROM fixture_rejections ORDER BY seq")):
            if expected!=self.db.execute(sql).fetchall():
                raise ValueError("operation projection mismatch")
        for kind,table in (("net","fixture_reconciliation"),("gross","fixture_gross")):
            actual={oid:(p,o,s) for oid,p,o,s in self.db.execute("SELECT observation_id,payload,outcome,event_seq FROM "+table)}
            if actual!=observations[kind]:
                raise ValueError("observation projection mismatch")
        # Recovery may add a halt independently of the operation stream.
        # Never permit a persisted state to clear a halt required by replay.
        if (replay.halted and not state.halted) or replace(replay,halted=state.halted)!=state:
            raise ValueError("operation exposure mismatch")

    def _verify_availability(self,state):
        receipt=self.db.execute("SELECT payload FROM fixture_receipt WHERE id=1").fetchone()
        rows=self.db.execute("SELECT seq,available_ms,event_id,payload,outcome FROM fixture_availability ORDER BY seq")
        previous=json.loads(receipt[0])["admission"]["asof_ms"] if receipt else 0
        replay=Exposure(state.intent) if state is not None else None
        accepted=[]
        rejected=[]
        seen={}
        for expected,(seq,stamp,eid,payload,outcome) in enumerate(rows,1):
            event=ExecutionEvent(**json.loads(payload))
            if (receipt is None or replay is None or seq!=expected or type(stamp) is not int
                    or stamp<previous or eid!=event.event_id or encode(event)!=payload):
                raise ValueError("invalid availability evidence")
            previous=stamp
            # An intent mismatch is a replayable rejection (or identity
            # conflict), not by itself corruption of the availability record.
            # The independently replayed outcome and projections must agree.
            if eid in seen:
                old_stamp,old_payload=seen[eid]
                if old_payload==payload:
                    if old_stamp!=stamp:
                        raise ValueError("duplicate availability mismatch")
                    actual="duplicate"
                else:
                    actual="conflict_halted"
                    rejected.append((payload,"conflict"))
                    replay=replace(replay,halted=True)
            else:
                try:
                    replay=reduce_event(replay,event)
                except ValueError:
                    actual="invalid_halted"
                    rejected.append((payload,"invalid_transition"))
                    replay=replace(replay,halted=True)
                else:
                    actual="applied"
                    seen[eid]=(stamp,payload)
                    accepted.append((eid,payload))
            if outcome!=actual:
                raise ValueError("availability outcome mismatch")
        if receipt is not None:
            if accepted!=self.db.execute("SELECT event_id,payload FROM fixture_events ORDER BY seq").fetchall():
                raise ValueError("missing or inconsistent event availability")
            actual=self.db.execute("SELECT payload,reason FROM fixture_rejections WHERE reason IN ('conflict','invalid_transition') ORDER BY seq").fetchall()
            if rejected!=actual:
                raise ValueError("missing rejection availability")

    def _receipt_intent(self, receipt, side):
        from .execution_intent import from_receipt
        from .bound_risk_receipt import recover_bound_intent
        from .risk_receipt import RiskReceipt
        if type(receipt) is not RiskReceipt or not receipt.verify_integrity():
            raise ValueError("invalid receipt integrity")
        if json.loads(receipt.payload).get("protocol") == "bound_risk_receipt_v1":
            return recover_bound_intent(receipt)
        if self._require_bound_receipt:
            raise ValueError("bound receipt required")
        return from_receipt(receipt, side=side)

    def _verify_receipt(self,state):
        from .risk_receipt import RiskReceipt
        from .execution_intent import from_receipt
        row=self.db.execute("SELECT payload,sha256 FROM fixture_receipt WHERE id=1").fetchone()
        required=self.db.execute("SELECT receipt_required FROM fixture_execution_v1 WHERE id=1").fetchone()[0]
        if required not in (0,1) or bool(required)!=(row is not None):
            raise ValueError("receipt presence mismatch")
        if self._require_bound_receipt and state is not None and row is None:
            raise ValueError("bound receipt required")
        if row is not None:
            if state is None or self._receipt_intent(RiskReceipt(*row),state.intent.side)!=state.intent:
                raise ValueError("receipt intent mismatch")

    def begin(self,intent,*,receipt=None):
        if type(intent) is not ExecutionIntent:
            raise ValueError("typed intent required")
        if self._require_bound_receipt and receipt is None:
            raise ValueError("bound receipt required")
        with self.transaction():
            halted,state=self.db.execute("SELECT halted,state FROM fixture_execution_v1 WHERE id=1").fetchone()
            if halted or state is not None:
                raise ValueError("halted or intent already exists")
            if receipt is not None:
                from .execution_intent import from_receipt
                if self._receipt_intent(receipt,intent.side)!=intent:
                    raise ValueError("receipt intent mismatch")
                self.db.execute("INSERT INTO fixture_receipt VALUES(1,?,?)",(receipt.payload,receipt.sha256))
            self.db.execute("UPDATE fixture_execution_v1 SET state=?,receipt_required=? WHERE id=1",(encode(Exposure(intent)),int(receipt is not None)))

    def state(self):
        halted,raw=self.db.execute("SELECT halted,state FROM fixture_execution_v1 WHERE id=1").fetchone()
        if raw is None:
            return None
        data=json.loads(raw)
        data["intent"]=ExecutionIntent(**data["intent"])
        return replace(Exposure(**data),halted=bool(halted) or data["halted"])

    def apply(self,event,*,available_ms=None):
        if type(event) is not ExecutionEvent:
            raise ValueError("typed event required")
        payload=encode(event)
        with self.transaction():
            required=self.db.execute("SELECT receipt_required FROM fixture_execution_v1 WHERE id=1").fetchone()[0]
            if bool(required)!=(available_ms is not None):
                raise ValueError("availability requirement mismatch")
            if available_ms is not None:
                if type(available_ms) is not int or available_ms<0:
                    raise ValueError("invalid availability")
                self._check_observation_clock(available_ms)
                prior=self.db.execute("SELECT available_ms,payload FROM fixture_availability WHERE event_id=? ORDER BY seq LIMIT 1",(event.event_id,)).fetchone()
                if prior is not None and prior[1]==payload and prior[0]!=available_ms:
                    raise ValueError("duplicate availability mismatch")
            def finish(outcome):
                if available_ms is not None:
                    self.db.execute("INSERT INTO fixture_availability(available_ms,event_id,payload,outcome) VALUES(?,?,?,?)",(available_ms,event.event_id,payload,outcome))
                    self._record_operation("execution",available_ms,payload,outcome)
                return outcome
            old=self.db.execute("SELECT payload FROM fixture_events WHERE event_id=?",(event.event_id,)).fetchone()
            if old:
                if old[0]==payload:
                    return finish("duplicate")
                self.db.execute("UPDATE fixture_execution_v1 SET halted=1 WHERE id=1")
                self.db.execute("INSERT INTO fixture_rejections(payload,reason) VALUES(?,?)",(payload,"conflict"))
                return finish("conflict_halted")
            try:
                next_state=reduce_event(self.state(),event)
            except ValueError:
                self.db.execute("UPDATE fixture_execution_v1 SET halted=1 WHERE id=1")
                self.db.execute("INSERT INTO fixture_rejections(payload,reason) VALUES(?,?)",(payload,"invalid_transition"))
                return finish("invalid_halted")
            self.db.execute("INSERT INTO fixture_events(event_id,payload) VALUES(?,?)",(event.event_id,payload))
            self.db.execute("UPDATE fixture_execution_v1 SET state=?,halted=MAX(halted,?) WHERE id=1",(encode(next_state),int(next_state.halted)))
            return finish("applied")

    def reconcile_flat(self,observation,now_ms):
        if type(observation) is not FlatObservation or type(now_ms) is not int:
            raise ValueError("typed reconciliation inputs required")
        payload=json.dumps({"observation":asdict(observation),"now_ms":now_ms},
                           sort_keys=True,separators=(",",":"),allow_nan=False)
        with self.transaction():
            self._check_observation_clock(now_ms)
            self.db.execute("UPDATE fixture_execution_v1 SET halted=1 WHERE id=1")
            old=self.db.execute("SELECT payload,outcome FROM fixture_reconciliation WHERE observation_id=?",
                                (observation.observation_id,)).fetchone()
            if old:
                if old[0]!=payload:
                    self.db.execute("INSERT INTO fixture_rejections(payload,reason) VALUES(?,?)",
                                    (payload,"reconciliation_conflict"))
                    return self._record_operation("net",now_ms,payload,"conflict_halted")
                return self._record_operation("net",now_ms,payload,"duplicate")
            state=self.state()
            if state is None:
                self.db.execute("INSERT INTO fixture_rejections(payload,reason) VALUES(?,?)",
                                (payload,"missing_intent"))
                return self._record_operation("net",now_ms,payload,"missing_intent")
            outcome=assess_flat(state,observation,now_ms)
            seq=self.db.execute("SELECT COALESCE(MAX(seq),0) FROM fixture_events").fetchone()[0]
            self.db.execute("INSERT INTO fixture_reconciliation VALUES(?,?,?,?)",
                            (observation.observation_id,payload,outcome,seq))
            # Assessment is audit evidence only. Never erase unresolved lifecycle.
            return self._record_operation("net",now_ms,payload,outcome)

    def confirmed_flat(self):
        """Derived terminal assessment, not a mutation of the event history."""
        with self.transaction():
            state=self.state()
            if state is None or state.open_units or state.state not in ("unknown","rejected","closed"):
                return False
            seq=self.db.execute("SELECT COALESCE(MAX(seq),0) FROM fixture_events").fetchone()[0]
            return self.db.execute(
                "SELECT 1 FROM fixture_reconciliation WHERE event_seq=? AND outcome='synthetic_flat_consistent' LIMIT 1",
                (seq,)).fetchone() is not None

    def fresh_flat(self, now_ms):
        """Conservative synthetic assessment; never broker proof or release authority.

        Any rejected event or contradictory observation permanently disqualifies
        this single-intent fixture. Historical confirmed_flat remains audit-only.
        """
        if type(now_ms) is not int or now_ms<0:
            return False
        with self.transaction():
            state=self.state()
            if state is None or state.open_units or state.state not in ("unknown","rejected","closed"):
                return False
            if self.db.execute("SELECT 1 FROM fixture_rejections LIMIT 1").fetchone():
                return False
            seq=self.db.execute("SELECT COALESCE(MAX(seq),0) FROM fixture_events").fetchone()[0]
            latest=None
            for payload,outcome in self.db.execute(
                    "SELECT payload,outcome FROM fixture_reconciliation WHERE event_seq=? ORDER BY rowid",
                    (seq,)):
                data=json.loads(payload)
                observation=FlatObservation(**data["observation"])
                if (outcome!="synthetic_flat_consistent"
                        or assess_flat(state,observation,data["now_ms"])!=outcome
                        or (latest is not None and observation.observed_ms<latest.observed_ms)):
                    return False
                latest=observation
            return (latest is not None
                    and self._observation_after_execution(latest.observed_ms,now_ms)
                    and assess_flat(state,latest,now_ms)=="synthetic_flat_consistent")

    def close(self):
        if self._owner_fd is not None:
            try:
                self.db.close()
            finally:
                os.close(self._owner_fd)
                self._owner_fd=None

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()
