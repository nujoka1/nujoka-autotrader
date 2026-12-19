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

    def __post_init__(self):
        identifier(self.event_id)
        if (type(self.intent_id) is not str or len(self.intent_id)!=64
                or any(c not in "0123456789abcdef" for c in self.intent_id)
                or self.kind not in ("fill","reject","unknown","protect","close_request","close_fill")
                or type(self.units) is not int or not 0<=self.units<=10000
                or ((self.kind in ("fill","protect","close_fill")) != (self.units>0))):
            raise ValueError("invalid synthetic event")


@dataclass(frozen=True)
class Exposure:
    intent: ExecutionIntent
    filled: int = 0
    closed: int = 0
    protected: int = 0
    state: str = "pending"
    halted: bool = False

    @property
    def open_units(self):
        return self.filled-self.closed

    @property
    def trading_authorized(self):
        return False


def reduce_event(state, event):
    if type(state) is not Exposure or type(event) is not ExecutionEvent:
        raise ValueError("typed fixture required")
    if event.intent_id != state.intent.intent_id:
        raise ValueError("intent mismatch")
    if state.state in ("rejected","closed","unknown"):
        raise ValueError("terminal or reconciliation required")
    kind=event.kind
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
        if event.units!=state.open_units or state.open_units<=0:
            raise ValueError("incomplete protection")
        return replace(state,protected=event.units,state="protected")
    if kind=="close_request" and state.state in ("open_unprotected","protected"):
        return replace(state,state="closing",halted=True)
    if kind=="close_fill" and state.state=="closing":
        if event.units>state.open_units:
            raise ValueError("overclose")
        closed=state.closed+event.units
        # Zero known exposure is not proof of flatness: residual entry may exist.
        return replace(state,closed=closed,protected=0,
                       state="unknown" if closed==state.filled else "closing",halted=True)
    raise ValueError("illegal lifecycle transition")
