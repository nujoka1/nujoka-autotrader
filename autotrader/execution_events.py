"""Pure fixture reducer; persistence and reconciliation are separate gates."""
from dataclasses import dataclass, replace
from .execution_intent import ExecutionIntent
from .execution_ledger import identifier


@dataclass(frozen=True)
class ExecutionEvent:
    event_id: str
    intent_id: str
    kind: str
    units: int = 0
    stop_id: str | None = None
    stop_distance_points: int | None = None

    def __post_init__(self):
        identifier(self.event_id)
        if (type(self.intent_id) is not str or len(self.intent_id)!=64
                or any(c not in "0123456789abcdef" for c in self.intent_id)
                or self.kind not in ("fill","reject","unknown","protect","close_request","close_fill")
                or type(self.units) is not int or not 0<=self.units<=10000
                or ((self.kind in ("fill","protect","close_fill")) != (self.units>0))):
            raise ValueError("invalid synthetic event")
        if self.kind=="protect":
            identifier(self.stop_id)
            if type(self.stop_distance_points) is not int or not 0<self.stop_distance_points<=100000:
                raise ValueError("invalid protection distance")
        elif self.stop_id is not None or self.stop_distance_points is not None:
            raise ValueError("unexpected protection fields")


@dataclass(frozen=True)
class Exposure:
    intent: ExecutionIntent
    filled: int = 0
    closed: int = 0
    protected: int = 0
    state: str = "pending"
    halted: bool = False
    stop_id: str | None = None

    def __post_init__(self):
        if (type(self.intent) is not ExecutionIntent
                or any(type(v) is not int for v in (self.filled,self.closed,self.protected))
                or not 0<=self.closed<=100_000_000 or not 0<=self.filled<=100_000_000
                or not 0<=self.protected<=max(0,self.filled-self.closed)
                or type(self.halted) is not bool
                or self.state not in ("pending","rejected","open_unprotected","protected","closing","unknown","closed")):
            raise ValueError("invalid exposure state")
        if (self.filled>self.intent.units or self.closed>self.filled) and (self.state!="unknown" or not self.halted):
            raise ValueError("abnormal exposure requires unknown halted state")
        if self.state in ("pending","rejected") and (self.filled or self.closed or self.protected or self.stop_id is not None):
            raise ValueError("unfilled state contains exposure")
        if self.state=="closed" and (self.open_units or self.protected or self.stop_id is not None):
            raise ValueError("closed state contains exposure")
        if self.state in ("open_unprotected","closing","unknown") and not self.halted:
            raise ValueError("unsafe state requires halt")
        if self.state=="open_unprotected" and (self.open_units<=0 or self.protected>=self.open_units):
            raise ValueError("invalid unprotected exposure")
        if bool(self.protected)!=(self.stop_id is not None):
            raise ValueError("protection identity mismatch")
        if self.state=="protected" and (self.protected!=self.open_units or not self.stop_id or self.open_units<=0):
            raise ValueError("invalid protected state")
        if self.stop_id is not None:
            identifier(self.stop_id)

    @property
    def open_units(self):
        return self.filled-self.closed

    @property
    def directional_units(self):
        return self.intent.side*self.open_units

    @property
    def trading_authorized(self):
        return False


def reduce_event(state, event):
    if type(state) is not Exposure or type(event) is not ExecutionEvent:
        raise ValueError("typed fixture required")
    if event.intent_id != state.intent.intent_id:
        raise ValueError("intent mismatch")
    kind=event.kind
    # Execution facts are not new order instructions. Preserve late entry fills
    # without clearing uncertainty.
    if kind=="fill" and (state.state in ("closing","unknown","rejected","closed") or state.filled+event.units>state.intent.units):
        total=state.filled+event.units
        return replace(state,filled=total,state="unknown",halted=True)
    if kind=="close_fill" and state.state in ("unknown","closing"):
        return replace(state,closed=state.closed+event.units,protected=0,stop_id=None,
                       state="unknown" if state.state=="unknown" or event.units>=state.open_units else "closing",halted=True)
    if state.state in ("rejected","closed","unknown"):
        raise ValueError("terminal or reconciliation required")
    if kind=="unknown":
        return replace(state,state="unknown",halted=True)
    if kind=="reject" and state.state=="pending" and state.filled==0:
        return replace(state,state="rejected")
    if kind=="fill" and state.state in ("pending","open_unprotected","protected"):
        total=state.filled+event.units
        if total>state.intent.units:
            raise ValueError("overfill")
        return replace(state,filled=total,state="open_unprotected",halted=True)
    if kind=="protect" and state.state in ("open_unprotected","protected"):
        if (event.units!=state.open_units or state.open_units<=0
                or event.stop_distance_points!=state.intent.stop_points):
            raise ValueError("incomplete protection")
        return replace(state,protected=event.units,stop_id=event.stop_id,state="protected")
    if kind=="close_request" and state.state in ("open_unprotected","protected"):
        return replace(state,state="closing",halted=True)
    if kind=="close_fill" and state.state=="closing":
        if event.units>state.open_units:
            raise ValueError("overclose")
        closed=state.closed+event.units
        # Zero known exposure is not proof of flatness: residual entry may exist.
        return replace(state,closed=closed,protected=0,stop_id=None,
                       state="unknown" if closed==state.filled else "closing",halted=True)
    raise ValueError("illegal lifecycle transition")
