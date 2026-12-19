"""Offline baseline contracts. Hash labels do not establish authenticity."""
from dataclasses import dataclass
from decimal import Decimal
from .stand_down_observations import (
    amount, digest, identity, ObservationStamp, EquityObservation, CostObservation,
)
from .supervisor_health import counter

DAY_MS=86400000

@dataclass(frozen=True)
class EquityBaseline:
    account_id: str
    day_start_ms: int
    day_start_equity: Decimal
    peak_equity: Decimal
    available_ms: int
    evidence_sha256: str

    def __post_init__(self):
        identity(self.account_id)
        counter(self.day_start_ms)
        counter(self.available_ms)
        if self.day_start_ms%DAY_MS or self.available_ms<self.day_start_ms:
            raise ValueError("invalid UTC day baseline")
        amount(self.day_start_equity,positive=True)
        amount(self.peak_equity,positive=True)
        if self.peak_equity<self.day_start_equity:
            raise ValueError("peak below day baseline")
        digest(self.evidence_sha256)

@dataclass(frozen=True)
class CostBaseline:
    account_id: str
    definition_sha256: str
    cost_per_unit: Decimal
    sample_count: int
    window_start_ms: int
    window_end_ms: int
    available_ms: int
    evidence_sha256: str

    def __post_init__(self):
        identity(self.account_id)
        digest(self.definition_sha256)
        digest(self.evidence_sha256)
        amount(self.cost_per_unit,positive=True)
        for value in (self.sample_count,self.window_start_ms,self.window_end_ms,self.available_ms):
            counter(value)
        if not 1<=self.sample_count<=1000000 or not self.window_start_ms<self.window_end_ms<=self.available_ms:
            raise ValueError("invalid baseline sample or chronology")

def qualify(observation, now_ms, *, account_id, max_age_ms=2000, previous=None):
    """Return a diagnostic reason; identical repeats do not count as new evidence."""
    if type(observation) not in (EquityObservation,CostObservation):
        return "invalid_observation"
    try:
        counter(now_ms)
        identity(account_id)
    except ValueError:
        return "invalid_context"
    if type(max_age_ms) is not int or not 1<=max_age_ms<=10000:
        return "invalid_context"
    stamp=observation.stamp
    if stamp.account_id!=account_id:
        return "account_mismatch"
    if not 0<=now_ms-stamp.observed_ms<=max_age_ms or stamp.available_ms>now_ms:
        return "stale_or_future"
    if previous is not None:
        if type(previous) is not type(observation) or previous.stamp.account_id!=account_id:
            return "previous_context_mismatch"
        old=previous.stamp
        if stamp.sequence==old.sequence:
            return "duplicate" if observation==previous else "sequence_conflict"
        if stamp.sequence<old.sequence or stamp.observed_ms<old.observed_ms or stamp.available_ms<old.available_ms:
            return "observation_regression"
        if stamp.sequence!=old.sequence+1:
            return "sequence_gap"
        if type(observation) is CostObservation and observation.execution_id==previous.execution_id:
            return "execution_identity_reused"
    if type(observation) is EquityObservation:
        if not observation.includes_unrealized:
            return "incomplete_equity"
        if not observation.cash_flows_reconciled:
            return "unreconciled_cash_flows"
    return "qualified"
