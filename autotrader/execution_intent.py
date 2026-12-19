"""Synthetic intent identity; never confers dispatch authority."""
from dataclasses import dataclass, asdict
from decimal import Decimal
from hashlib import sha256
import json

from .risk_receipt import RiskReceipt, _encode
from .execution_ledger import identifier


@dataclass(frozen=True)
class ExecutionIntent:
    receipt_sha256: str
    candidate_id: str
    symbol: str
    side: int
    units: int
    stop_points: int

    def __post_init__(self):
        identifier(self.candidate_id)
        if (type(self.receipt_sha256) is not str or len(self.receipt_sha256)!=64
                or any(c not in "0123456789abcdef" for c in self.receipt_sha256)
                or self.symbol!="EURUSD"
                or type(self.side) is not int or self.side not in (-1,1)
                or type(self.units) is not int or not 0<self.units<=10000
                or type(self.stop_points) is not int or not 0<self.stop_points<=100000):
            raise ValueError("invalid synthetic intent")

    @property
    def intent_id(self):
        return sha256(_encode({"protocol":"execution_intent_fixture_v1",
                               **asdict(self)})).hexdigest()

    @property
    def trading_authorized(self):
        return False


def from_receipt(receipt, *, side):
    """Bind fixture values, not authenticated risk approval."""
    if type(receipt) is not RiskReceipt or not receipt.verify_integrity():
        raise ValueError("invalid receipt integrity")
    if len(receipt.payload)>4*1024*1024:
        raise ValueError("oversized receipt")
    try:
        data=json.loads(receipt.payload)
        if (data["protocol"]!="risk_admission_fixture_v2"
                or data["synthetic_only"] is not True
                or data["research_accepted"] is not False
                or data["trading_authorized"] is not False):
            raise ValueError("unsupported receipt")
        admission=data["admission"]
        risk=admission["risk"]
        contract=data["contract"]
        if (risk["allowed"] is not True
                or admission["candidate_id"]!=contract["candidate_id"]):
            raise ValueError("no hypothetical admission")
        units=Decimal(risk["units"])
        if not units.is_finite() or not 0<units<=10000 or units!=units.to_integral_value():
            raise ValueError("invalid admitted units")
        return ExecutionIntent(receipt.sha256, admission["candidate_id"],
                               "EURUSD",side,int(units),contract["stop_points"])
    except (KeyError,TypeError,ArithmeticError) as exc:
        raise ValueError("malformed receipt") from exc
