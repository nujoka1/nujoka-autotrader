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
