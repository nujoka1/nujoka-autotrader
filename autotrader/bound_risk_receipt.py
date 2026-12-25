"""Versioned synthetic receipt boundary; not an authenticated approval."""
from dataclasses import asdict
from hashlib import sha256
import json

from .bound_strategy_decision import BoundStrategyDecision
from .risk_receipt import RiskReceipt, record_admission, _encode
from .execution_intent import from_receipt, ExecutionIntent
from .candidate_risk import CandidateRisk
from .market_conditions import TimedQuote


def quote_fingerprint(quote):
    if type(quote) is not TimedQuote:
        raise ValueError("typed quote required")
    return sha256(_encode(asdict(quote))).hexdigest()


def issue_bound_receipt(asof_ms, *, decision, **inputs):
    if (type(decision) is not BoundStrategyDecision
            or type(asof_ms) is not int
            or not 0 <= asof_ms - decision.decision_ms <= 2000):
        raise ValueError("invalid or stale strategy decision")
    contract = inputs.get("contract")
    if (type(contract) is not CandidateRisk
            or contract.candidate_id != decision.candidate_id
            or contract.stop_points != decision.stop_points
            or quote_fingerprint(inputs.get("quote")) != decision.quote_sha256):
        raise ValueError("decision context mismatch")
    receipt = record_admission(asof_ms, **inputs)
    payload = _encode({
        "protocol": "bound_risk_receipt_v1",
        "admission": json.loads(receipt.payload)["admission"],
        "decision": asdict(decision),
        "decision_sha256": decision.sha256,
        "legacy_payload": receipt.payload.decode("utf-8"),
        "legacy_sha256": receipt.sha256,
    })
    return RiskReceipt(payload, sha256(payload).hexdigest())


def bound_intent(receipt, *, expected_decision, asof_ms):
    if (type(receipt) is not RiskReceipt or type(receipt.payload) is not bytes
            or len(receipt.payload) > 8 * 1024 * 1024
            or not receipt.verify_integrity()
            or type(expected_decision) is not BoundStrategyDecision
            or type(asof_ms) is not int):
        raise ValueError("invalid bound receipt")
    try:
        data = json.loads(receipt.payload)
        if (data["protocol"] != "bound_risk_receipt_v1"
                or data["decision"] != asdict(expected_decision)
                or data["decision_sha256"] != expected_decision.sha256
                or not 0 <= asof_ms - expected_decision.decision_ms <= 2000):
            raise ValueError("decision binding mismatch")
        legacy = RiskReceipt(data["legacy_payload"].encode("utf-8"),
                             data["legacy_sha256"])
        inner = json.loads(legacy.payload)
        admitted_ms = inner["admission"]["asof_ms"]
        if (data["admission"] != inner["admission"]
                or type(admitted_ms) is not int
                or not expected_decision.decision_ms <= admitted_ms <= asof_ms
                or sha256(_encode(inner["quote"])).hexdigest()
                != expected_decision.quote_sha256):
            raise ValueError("admission context mismatch")
        intent = from_receipt(legacy, side=expected_decision.side)
        if (intent.candidate_id != expected_decision.candidate_id
                or intent.stop_points != expected_decision.stop_points):
            raise ValueError("admitted contract mismatch")
        return ExecutionIntent(receipt.sha256, intent.candidate_id, intent.symbol,
                               intent.side, intent.units, intent.stop_points)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("malformed bound receipt") from exc


def recover_bound_intent(receipt):
    """Reconstruct at recorded admission time, not at restart wall time."""
    if type(receipt) is not RiskReceipt or not receipt.verify_integrity():
        raise ValueError("invalid recovery receipt")
    try:
        data = json.loads(receipt.payload)
        decision = BoundStrategyDecision(**data["decision"])
        return bound_intent(receipt, expected_decision=decision,
                            asof_ms=data["admission"]["asof_ms"])
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("malformed recovery receipt") from exc
