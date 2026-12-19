"""Synthetic reconciliation assessment; never authenticates a broker."""
from dataclasses import dataclass
from .execution_events import Exposure
from .execution_ledger import identifier


@dataclass(frozen=True)
class FlatObservation:
    observation_id: str
    intent_id: str
    observed_ms: int
    open_units: int
    pending_orders: int
    complete: bool

    def __post_init__(self):
        identifier(self.observation_id)
        if (type(self.intent_id) is not str or len(self.intent_id)!=64
                or any(c not in "0123456789abcdef" for c in self.intent_id)
                or any(type(v) is not int or v<0 for v in
                       (self.observed_ms,self.pending_orders))
                or type(self.open_units) is not int or abs(self.open_units)>100_000_000
                or type(self.complete) is not bool):
            raise ValueError("invalid synthetic observation")


def assess_flat(state, observation, now_ms):
    if type(state) is not Exposure or type(observation) is not FlatObservation:
        raise ValueError("typed reconciliation inputs required")
    if type(now_ms) is not int or not 0<=now_ms-observation.observed_ms<=2000:
        return "stale_or_future"
    if observation.intent_id!=state.intent.intent_id:
        return "intent_mismatch"
    if not observation.complete:
        return "incomplete"
    # Signed external units are account-direction units; any nonzero balance
    # precludes flatness, regardless of direction.
    if observation.open_units or observation.pending_orders:
        return "external_exposure"
    if state.open_units:
        return "local_exposure_unresolved"
    if state.state not in ("unknown","rejected","closed"):
        return "local_lifecycle_unresolved"
    return "synthetic_flat_consistent"
