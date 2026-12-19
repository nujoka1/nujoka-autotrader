"""Canonical research decision receipts, not signed release attestations."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json

from .decision_engine import decide
from .opportunity_evidence import OpportunityEvidence
from .opportunity_gate import OpportunityPolicy

PROTOCOL = "integrated_decision_fixture_v1"


def _encode(value):
    def convert(item):
        if type(item) is datetime and item.tzinfo is timezone.utc:
            return item.isoformat()
        raise TypeError("unsupported receipt value")
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      allow_nan=False, default=convert).encode("utf-8")


@dataclass(frozen=True)
class DecisionReceipt:
    payload: bytes
    sha256: str

    @property
    def trading_authorized(self):
        return False

    def verify_integrity(self):
        return sha256(self.payload).hexdigest() == self.sha256


def record_decision(asof_ms, *, conditions, sessions, calendar, evidence, policy):
    """Derive decision internally and bind all supplied candidate evidence.

    Receipt integrity is not authenticity. Raw upstream events, code revision
    and independent review receipts must be retained separately for replay.
    """
    if (type(evidence) is not tuple or len(evidence) > 1000
            or not all(type(item) is OpportunityEvidence for item in evidence)
            or type(policy) is not OpportunityPolicy):
        raise ValueError("invalid receipt inputs")
    ordered = tuple(sorted(evidence, key=lambda item: item.candidate_id))
    # Do not serialize unavailable candidate payloads into historical receipts.
    from .market_conditions import EPOCH
    from datetime import timedelta
    now = EPOCH + timedelta(milliseconds=asof_ms)
    available = tuple(item for item in ordered if item.available_at <= now)
    if len({item.candidate_id for item in available}) != len(available):
        raise ValueError("duplicate available candidate identity")
    decision = decide(asof_ms, conditions=conditions, sessions=sessions,
                      calendar=calendar, evidence=available, policy=policy)
    payload = _encode({
        "protocol": PROTOCOL,
        "synthetic_only": True,
        "research_accepted": False,
        "trading_authorized": False,
        "policy": asdict(policy),
        "available_evidence": [asdict(item) for item in available],
        "decision": asdict(decision),
    })
    return DecisionReceipt(payload, sha256(payload).hexdigest())
