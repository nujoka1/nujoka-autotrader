"""Offline admission receipt. Integrity is not authenticated provenance."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json

from .risk_admission import admit_fixture
from .market_conditions import EPOCH
from datetime import timedelta


def _encode(value):
    def convert(item):
        if type(item) is Decimal and item.is_finite():
            # Exact canonical coefficient/exponent without context rounding.
            if item.is_zero():
                return "0"
            sign, digits, exponent = item.as_tuple()
            digits = list(digits)
            while digits[-1] == 0:
                digits.pop()
                exponent += 1
            return ("-" if sign else "") + "".join(map(str, digits)) + "e" + str(exponent)
        if type(item) is datetime and item.tzinfo is timezone.utc:
            return item.isoformat()
        raise TypeError("unsupported receipt value")
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      allow_nan=False, default=convert).encode("utf-8")


@dataclass(frozen=True)
class RiskReceipt:
    payload: bytes
    sha256: str

    def verify_integrity(self):
        return sha256(self.payload).hexdigest() == self.sha256

    @property
    def trading_authorized(self):
        return False


def record_admission(asof_ms, *, conditions, sessions, calendar, evidence,
                     opportunity_policy, snapshot, risk_policy, contract, quote):
    result = admit_fixture(asof_ms, conditions=conditions, sessions=sessions,
                           calendar=calendar, evidence=evidence,
                           opportunity_policy=opportunity_policy, snapshot=snapshot,
                           risk_policy=risk_policy, contract=contract, quote=quote)
    now = EPOCH + timedelta(milliseconds=asof_ms)
    available = sorted((item for item in evidence if item.available_at <= now),
                       key=lambda item: item.candidate_id)
    payload = _encode({
        "protocol": "risk_admission_fixture_v2",
        "synthetic_only": True,
        "research_accepted": False,
        "trading_authorized": False,
        "available_evidence": [asdict(item) for item in available],
        "opportunity_policy": asdict(opportunity_policy),
        "risk_policy": asdict(risk_policy),
        "snapshot": asdict(snapshot),
        "contract": asdict(contract),
        "quote": asdict(quote),
        "admission": asdict(result),
    })
    return RiskReceipt(payload, sha256(payload).hexdigest())
