"""Offline rolling cost diagnostic; incomplete coverage never implies safety."""
from dataclasses import dataclass
from fractions import Fraction
from .monitoring_contract import MonitoringConfig
from .monitoring_event import MonitoringEvent
from .supervisor_health import counter

@dataclass(frozen=True)
class WindowAssessment:
    status: str
    sample_count: int
    total_units: int
    total_cost: Fraction

    @property
    def trading_authorized(self):
        return False

def assess_window(config, events, now_ms):
    if type(config) is not MonitoringConfig or type(events) is not tuple or len(events)>10000:
        raise ValueError("bounded typed window required")
    counter(now_ms)
    seen=set()
    units=0
    cost=Fraction(0)
    count=0
    last=None
    for event in events:
        if type(event) is not MonitoringEvent or event.stream!="cost":
            raise ValueError("typed cost history required")
        obs=event.observation
        stamp=obs.stamp
        if (stamp.account_id!=config.cost.account_id or obs.definition_sha256!=config.cost.definition_sha256
                or stamp.observed_ms<=config.cost.available_ms or event.assessed_ms>now_ms
                or obs.execution_id in seen):
            raise ValueError("invalid cost history")
        if last is not None and (stamp.sequence!=last.sequence+1 or stamp.observed_ms<last.observed_ms or stamp.available_ms<last.available_ms):
            raise ValueError("cost history discontinuity")
        seen.add(obs.execution_id)
        last=stamp
        if 0<=now_ms-stamp.observed_ms<=86400000:
            units+=obs.units
            cost+=Fraction(obs.cost_usd)
            count+=1
    if count<20 or config.cost.sample_count<20:
        status="insufficient_samples"
    elif cost>=2*Fraction(config.cost.cost_per_unit)*units:
        status="cost_breach"
    else:
        status="coverage_unproven"
    return WindowAssessment(status,count,units,cost)
