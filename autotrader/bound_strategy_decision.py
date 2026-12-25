"""Synthetic decision identity only; no authenticated provenance or order authority."""
from dataclasses import asdict, dataclass
from hashlib import sha256

from .execution_ledger import identifier
from .risk_receipt import _encode


@dataclass(frozen=True)
class BoundStrategyDecision:
    strategy_id: str
    candidate_id: str
    side: int
    decision_ms: int
    quote_sha256: str
    stop_points: int

    def __post_init__(self):
        for value in (self.strategy_id, self.candidate_id):
            if type(value) is not str:
                raise ValueError("invalid decision identity")
            identifier(value)
        if type(self.side) is not int or self.side not in (-1, 1):
            raise ValueError("invalid direction")
        if type(self.decision_ms) is not int or not 0 <= self.decision_ms < 2**63:
            raise ValueError("invalid decision time")
        if (type(self.quote_sha256) is not str or len(self.quote_sha256) != 64
                or any(c not in "0123456789abcdef" for c in self.quote_sha256)):
            raise ValueError("invalid quote fingerprint")
        if type(self.stop_points) is not int or not 0 < self.stop_points <= 100000:
            raise ValueError("invalid stop distance")

    @property
    def sha256(self):
        return sha256(_encode({"protocol": "bound_strategy_decision_v1",
                               **asdict(self)})).hexdigest()

    @property
    def trading_authorized(self):
        return False
