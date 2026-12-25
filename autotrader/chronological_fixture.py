"""Offline chronological fixture boundary; no broker or dispatch authority."""
from dataclasses import dataclass
import json
from .risk_receipt import record_admission
from .execution_intent import from_receipt, ExecutionIntent
from .fixture_execution_store import FixtureStore

@dataclass(frozen=True)
class FixtureStart:
    receipt_sha256: str
    intent: ExecutionIntent | None
    reason: str

    @property
    def trading_authorized(self):
        return False

    @property
    def flatten_authorized(self):
        return False

def start_fixture(store,asof_ms,*,side,conditions,sessions,calendar,evidence,
                  opportunity_policy,snapshot,risk_policy,contract,quote):
    if type(store) is not FixtureStore or store.state() is not None:
        raise ValueError("fresh fixture store required")
    if type(asof_ms) is not int or asof_ms<0 or type(side) is not int or side not in (-1,1):
        raise ValueError("invalid fixture context")
    receipt=record_admission(asof_ms,conditions=conditions,sessions=sessions,
                             calendar=calendar,evidence=evidence,
                             opportunity_policy=opportunity_policy,snapshot=snapshot,
                             risk_policy=risk_policy,contract=contract,quote=quote)
    if not receipt.verify_integrity():
        raise ValueError("invalid receipt")
    risk=json.loads(receipt.payload)["admission"]["risk"]
    if risk["allowed"] is not True:
        return FixtureStart(receipt.sha256,None,risk["reason"])
    intent=from_receipt(receipt,side=side)
    store.begin(intent,receipt=receipt)
    return FixtureStart(receipt.sha256,intent,risk["reason"])

@dataclass(frozen=True)
class AvailableEvent:
    available_ms: int
    event: object

    def __post_init__(self):
        from .execution_events import ExecutionEvent
        if type(self.available_ms) is not int or self.available_ms<0 or type(self.event) is not ExecutionEvent:
            raise ValueError("invalid available event")

def apply_sequence(store,start,events,*,asof_ms):
    """Bounded in-process synthetic batch; durable per-event availability watermark."""
    if (type(store) is not FixtureStore or type(start) is not FixtureStart
            or start.intent is None or type(events) is not tuple or len(events)>10000
            or type(asof_ms) is not int or asof_ms<0):
        raise ValueError("invalid sequence context")
    state=store.state()
    if state is None or state.intent!=start.intent:
        raise ValueError("intent mismatch")
    row=store.db.execute("SELECT payload,sha256 FROM fixture_receipt WHERE id=1").fetchone()
    if row is None or row[1]!=start.receipt_sha256:
        raise ValueError("missing admission evidence")
    store._verify_receipt(state)
    previous=json.loads(row[0])["admission"]["asof_ms"]
    last=store.db.execute("SELECT MAX(available_ms) FROM fixture_operations").fetchone()[0]
    if last is not None:
        previous=max(previous,last)
    if asof_ms<previous:
        raise ValueError("clock precedes admission")
    for item in events:
        if (type(item) is not AvailableEvent or not previous<=item.available_ms<=asof_ms
                or item.event.intent_id!=start.intent.intent_id):
            raise ValueError("invalid chronological event")
        previous=item.available_ms
    return tuple((item.available_ms,item.event.event_id,store.apply(item.event,available_ms=item.available_ms)) for item in events)

def reconcile_inventory(store,start,inventory,*,available_ms,asof_ms):
    """Apply complete or incomplete synthetic gross evidence; never authorize recovery."""
    from .gross_reconciliation import GrossObservation
    if (type(store) is not FixtureStore or type(start) is not FixtureStart
            or start.intent is None or type(inventory) is not GrossObservation
            or type(available_ms) is not int or type(asof_ms) is not int
            or not 0<=inventory.observation.observed_ms<=available_ms<=asof_ms
            or inventory.observation.intent_id!=start.intent.intent_id):
        raise ValueError("invalid chronological inventory")
    state=store.state()
    if state is None or state.intent!=start.intent:
        raise ValueError("intent mismatch")
    row=store.db.execute("SELECT sha256 FROM fixture_receipt WHERE id=1").fetchone()
    if row is None or row[0]!=start.receipt_sha256:
        raise ValueError("missing admission evidence")
    store._verify_receipt(state)
    return store.reconcile_gross(inventory,available_ms)

def assess_fixture_safety(directory,store,start,now,snapshot,policy):
    """Bind the deny-only supervisor diagnostic to a persisted fixture intent."""
    from .supervisor_health import Clock
    from .integrated_safety import record_safety
    if type(store) is not FixtureStore or type(start) is not FixtureStart or start.intent is None or type(now) is not Clock:
        raise ValueError("invalid safety context")
    with store.transaction():
        state=store.state()
        if state is None or state.intent!=start.intent:
            raise ValueError("intent mismatch")
        row=store.db.execute("SELECT sha256 FROM fixture_receipt WHERE id=1").fetchone()
        if row is None or row[0]!=start.receipt_sha256:
            raise ValueError("missing admission evidence")
        store._verify_receipt(state)
        store._check_observation_clock(now.utc_ms)
        store._verify_operations(state)
    return record_safety(directory,store,now,snapshot,policy)

def record_fixture_monitoring(directory,store,start,config,event,*,asof_ms):
    """Append typed monitoring evidence in an offline fixture context."""
    from .monitoring_contract import MonitoringConfig
    from .monitoring_event import MonitoringEvent
    from .monitoring_store import append,recover
    from .cross_store_receipt import publish_monitoring
    if (type(store) is not FixtureStore or type(start) is not FixtureStart
            or start.intent is None or type(config) is not MonitoringConfig
            or type(event) is not MonitoringEvent or type(asof_ms) is not int
            or not 0<=event.assessed_ms<=asof_ms):
        raise ValueError("invalid monitoring context")
    with store.transaction():
        state=store.state()
        if state is None or state.intent!=start.intent:
            raise ValueError("intent mismatch")
        row=store.db.execute("SELECT sha256 FROM fixture_receipt WHERE id=1").fetchone()
        if row is None or row[0]!=start.receipt_sha256:
            raise ValueError("missing admission evidence")
        store._verify_receipt(state)
        store._check_observation_clock(event.assessed_ms)
        store._verify_operations(state)
        checkpoint=store.db.execute("SELECT COALESCE(MAX(seq),0) FROM fixture_operations").fetchone()[0]
        prior,_=recover(directory,config)
        result=[]
        def append_verified():
            state,status=append(directory,config,event)
            recovered,recovery_status=recover(directory,config)
            if recovered!=state or recovery_status!="recovered_halted":
                raise ValueError("monitoring checkpoint verification failed")
            result.append((state,status))
            return recovered.sha256
        publish_monitoring(directory,receipt_sha256=start.receipt_sha256,
                           intent_id=start.intent.intent_id,config_sha256=config.sha256,
                           event_payload=event.canonical(),prior_sha256=prior.sha256,
                           operation_seq=checkpoint,append_verified=append_verified)
        return result[0]

def inspect_fixture_monitoring(directory,store,start,config):
    """Recover actual monitoring evidence and inspect its association; never rearm."""
    from .monitoring_contract import MonitoringConfig
    from .monitoring_store import recover
    from .cross_store_receipt import inspect_monitoring_receipt
    if (type(store) is not FixtureStore or type(start) is not FixtureStart
            or start.intent is None or type(config) is not MonitoringConfig):
        raise ValueError("invalid monitoring recovery context")
    with store.transaction():
        state=store.state()
        if state is None or state.intent!=start.intent:
            raise ValueError("intent mismatch")
        row=store.db.execute("SELECT sha256 FROM fixture_receipt WHERE id=1").fetchone()
        if row is None or row[0]!=start.receipt_sha256:
            raise ValueError("missing admission evidence")
        store._verify_receipt(state)
        store._verify_operations(state)
        checkpoint=store.db.execute("SELECT COALESCE(MAX(seq),0) FROM fixture_operations").fetchone()[0]
        recovered,status=recover(directory,config)
        if status!="recovered_halted":
            raise ValueError("monitoring recovery not halted")
        return inspect_monitoring_receipt(directory,receipt_sha256=start.receipt_sha256,
            intent_id=start.intent.intent_id,config_sha256=config.sha256,
            current_sha256=recovered.sha256,operation_seq=checkpoint)


def start_bound_fixture(store, asof_ms, *, decision, **inputs):
    """New synthetic admission path; never accepts a caller-supplied receipt."""
    from .bound_risk_receipt import issue_bound_receipt, bound_intent
    if type(store) is not FixtureStore or store.state() is not None:
        raise ValueError("fresh fixture store required")
    if not store._require_bound_receipt:
        raise ValueError("bound receipt store required")
    receipt = issue_bound_receipt(asof_ms, decision=decision, **inputs)
    risk = json.loads(receipt.payload)["admission"]["risk"]
    if risk["allowed"] is not True:
        return FixtureStart(receipt.sha256, None, risk["reason"])
    intent = bound_intent(receipt, expected_decision=decision, asof_ms=asof_ms)
    store.begin(intent, receipt=receipt)
    return FixtureStart(receipt.sha256, intent, risk["reason"])
