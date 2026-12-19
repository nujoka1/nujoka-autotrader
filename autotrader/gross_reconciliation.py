"""Synthetic gross inventory assessment; never a broker attestation."""
from dataclasses import dataclass
from .fixture_reconciliation import FlatObservation, assess_flat

@dataclass(frozen=True)
class GrossObservation:
    observation: FlatObservation
    long_units: int
    short_units: int
    inventory_complete: bool

    def __post_init__(self):
        if (type(self.observation) is not FlatObservation
                or any(type(v) is not int or not 0<=v<=100_000_000
                       for v in (self.long_units,self.short_units))
                or type(self.inventory_complete) is not bool):
            raise ValueError("invalid gross inventory")
        if self.long_units-self.short_units!=self.observation.open_units:
            raise ValueError("net and gross inventory mismatch")

    @property
    def trading_authorized(self):
        return False

def assess_gross_flat(state, inventory, now_ms):
    if type(inventory) is not GrossObservation:
        raise ValueError("typed gross inventory required")
    outcome=assess_flat(state,inventory.observation,now_ms)
    if outcome!="synthetic_flat_consistent":
        return outcome
    if not inventory.inventory_complete:
        return "gross_inventory_incomplete"
    if inventory.long_units or inventory.short_units:
        return "gross_exposure"
    return "synthetic_gross_flat_consistent"
