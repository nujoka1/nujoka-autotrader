"""Synthetic-only drift diagnostic. Never an admission authority."""
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from .stand_down_observations import amount, identity, digest
from .supervisor_health import counter

@dataclass(frozen=True)
class Reference:
    mean: Decimal
    scale: Decimal
    evidence_sha256: str
    threshold: int
    def __post_init__(self):
        amount(self.mean)
        amount(self.scale,positive=True)
        digest(self.evidence_sha256)
        if type(self.threshold) is not int or self.threshold not in (4,6,8,10,12):
            raise ValueError("unregistered threshold")

@dataclass(frozen=True)
class ReturnObservation:
    execution_id: str
    sequence: int
    available_ms: int
    net_r: Decimal
    reconciled: bool
    def __post_init__(self):
        identity(self.execution_id)
        counter(self.sequence)
        counter(self.available_ms)
        amount(self.net_r)
        if self.reconciled is not True:
            raise ValueError("reconciled completed return required")

@dataclass(frozen=True)
class DriftState:
    reference: Reference
    observations: tuple[ReturnObservation,...]=()
    cusum: Fraction=Fraction(0)
    rolling: tuple[Fraction,...]=()
    first_alarm: int | None=None
    @property
    def trading_authorized(self):
        return False

def advance(state, observation, now_ms):
    if type(state) is not DriftState or type(state.reference) is not Reference or type(observation) is not ReturnObservation:
        raise ValueError("typed drift context required")
    counter(now_ms)
    if observation.available_ms>now_ms:
        raise ValueError("future observation")
    if len(state.observations)>=10000:
        raise ValueError("capacity exhausted")
    if any(o.execution_id==observation.execution_id for o in state.observations):
        raise ValueError("execution identity reused")
    if state.observations:
        prior=state.observations[-1]
        if observation.sequence!=prior.sequence+1 or observation.available_ms<prior.available_ms:
            raise ValueError("observation discontinuity")
    z=(Fraction(observation.net_r)-Fraction(state.reference.mean))/Fraction(state.reference.scale)
    score=max(Fraction(0),state.cusum-z-Fraction(1,4))
    rolling=(state.rolling+(z,))[-20:]
    alarm=state.first_alarm
    if alarm is None and score>=state.reference.threshold:
        alarm=observation.sequence
    return replace(state,observations=state.observations+(observation,),cusum=score,rolling=rolling,first_alarm=alarm)

def rolling_mean(state):
    if len(state.rolling)!=20:
        return None
    return sum(state.rolling,Fraction(0))/20
