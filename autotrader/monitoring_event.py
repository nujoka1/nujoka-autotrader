"""Canonical offline monitoring event; not authenticated broker evidence."""
from dataclasses import dataclass, asdict
import json
from .risk_receipt import _encode
from .monitoring_decode import _pairs, _constant, _decimal
from .stand_down_observations import ObservationStamp, EquityObservation, CostObservation
from .supervisor_health import counter

@dataclass(frozen=True)
class MonitoringEvent:
    observation: EquityObservation | CostObservation
    assessed_ms: int

    def __post_init__(self):
        if type(self.observation) not in (EquityObservation,CostObservation):
            raise ValueError("typed observation required")
        counter(self.assessed_ms)
        if self.assessed_ms<self.observation.stamp.available_ms:
            raise ValueError("assessment precedes availability")

    @property
    def stream(self):
        return "equity" if type(self.observation) is EquityObservation else "cost"

    @property
    def sequence(self):
        return self.observation.stamp.sequence

    @property
    def execution_id(self):
        return self.observation.execution_id if self.stream=="cost" else None

    def canonical(self):
        return _encode({"protocol":"monitoring_event_v1","stream":self.stream,
                        "assessed_ms":self.assessed_ms,"observation":asdict(self.observation),
                        "trading_authorized":False})

def decode_event(payload):
    if type(payload) is not bytes or not 1<=len(payload)<=8192:
        raise ValueError("invalid event payload")
    try:
        data=json.loads(payload.decode("utf-8"),object_pairs_hook=_pairs,parse_constant=_constant)
        if type(data) is not dict or set(data)!={"protocol","stream","assessed_ms","observation","trading_authorized"}:
            raise ValueError("invalid event envelope")
        if data["protocol"]!="monitoring_event_v1" or data["trading_authorized"] is not False:
            raise ValueError("invalid event flags")
        fields=dict(data["observation"])
        fields["stamp"]=ObservationStamp(**fields["stamp"])
        if data["stream"]=="equity":
            fields["equity_usd"]=_decimal(fields["equity_usd"])
            observation=EquityObservation(**fields)
        elif data["stream"]=="cost":
            fields["cost_usd"]=_decimal(fields["cost_usd"])
            observation=CostObservation(**fields)
        else:
            raise ValueError("unknown event stream")
        event=MonitoringEvent(observation,data["assessed_ms"])
        if event.canonical()!=payload:
            raise ValueError("noncanonical event")
        return event
    except (TypeError,KeyError,RecursionError,UnicodeError) as exc:
        raise ValueError("invalid event encoding") from exc
