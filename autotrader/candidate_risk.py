"""Offline candidate risk parameter identity, not authenticated approval."""
from dataclasses import dataclass
from hashlib import sha256
import json
from decimal import Decimal
from .opportunity_evidence import OpportunityEvidence
from .risk_gate import Snapshot


@dataclass(frozen=True)
class CandidateRisk:
    candidate_id: str
    strategy_sha256: str
    stop_points: int
    extra_cost_points: int

    def __post_init__(self):
        if (type(self.candidate_id) is not str or not self.candidate_id
                or type(self.strategy_sha256) is not str
                or len(self.strategy_sha256) != 64
                or any(c not in "0123456789abcdef" for c in self.strategy_sha256)
                or type(self.stop_points) is not int
                or not 0 < self.stop_points <= 100000
                or type(self.extra_cost_points) is not int
                or not 0 <= self.extra_cost_points <= 100000):
            raise ValueError("invalid candidate risk contract")

    @property
    def config_sha256(self):
        payload = {"protocol": "candidate_risk_fixture_v1",
                   "candidate_id": self.candidate_id,
                   "strategy_sha256": self.strategy_sha256,
                   "stop_points": self.stop_points,
                   "extra_cost_points": self.extra_cost_points}
        return sha256(json.dumps(payload, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")).hexdigest()


def matches(contract, evidence, snapshot):
    """Check explicit fixture identity and EUR/USD point conversion.

    This digest covers only this risk contract, not the entire strategy
    configuration. It is not a signature or proof of evaluation provenance.
    """
    if (type(contract) is not CandidateRisk
            or type(evidence) is not OpportunityEvidence
            or type(snapshot) is not Snapshot):
        return False
    return (contract.candidate_id == evidence.candidate_id
            and contract.strategy_sha256 == evidence.strategy_sha256
            and contract.config_sha256 == evidence.config_sha256
            and type(snapshot.stop_distance) is Decimal
            and type(snapshot.extra_cost_per_unit) is Decimal
            and snapshot.stop_distance.is_finite()
            and snapshot.extra_cost_per_unit.is_finite()
            and snapshot.stop_distance == Decimal(contract.stop_points)/100000
            and snapshot.extra_cost_per_unit == Decimal(contract.extra_cost_points)/100000)
