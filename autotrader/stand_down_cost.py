"""Synthetic cost drift diagnostic; no trading or rearm authority."""
from dataclasses import dataclass
from decimal import Decimal, Context, localcontext
from .stand_down_baselines import CostBaseline, qualify
from .stand_down_observations import CostObservation
from .supervisor_health import counter

@dataclass(frozen=True)
class CostAssessment:
    status: str
    reason: str
    sample_count: int = 0
    cost_per_unit: Decimal | None = None
    ratio: Decimal | None = None

    @property
    def stand_down_required(self):
        return self.status!="within_limits"

    @property
    def trading_authorized(self):
        return False

def assess_cost(observations, baseline, now_ms, *, min_samples=20, window_ms=86400000):
    """Assess a complete supplied fixture window, not authenticated execution history."""
    def invalid(reason):
        return CostAssessment("inconclusive",reason)
    if type(baseline) is not CostBaseline or type(observations) is not tuple:
        return invalid("invalid_context")
    try:
        counter(now_ms)
    except ValueError:
        return invalid("invalid_clock")
    if (type(min_samples) is not int or not 1<=min_samples<=10000
            or type(window_ms) is not int or not 1<=window_ms<=86400000
            or len(observations)>10000):
        return invalid("invalid_window_policy")
    if baseline.sample_count<min_samples or len(observations)<min_samples:
        return invalid("insufficient_samples")
    previous=None
    seen=set()
    for obs in observations:
        if type(obs) is not CostObservation:
            return invalid("invalid_cost_observation")
        stamp=obs.stamp
        # Historical executions need not be fresh at assessment time, but must
        # lie inside the declared window and be available by the assessment.
        if not 0<=now_ms-stamp.observed_ms<=window_ms or stamp.available_ms>now_ms:
            return invalid("outside_window_or_future")
        if stamp.observed_ms<baseline.available_ms or stamp.observed_ms<baseline.window_end_ms:
            return invalid("baseline_not_frozen_before_execution")
        if obs.definition_sha256!=baseline.definition_sha256:
            return invalid("cost_definition_mismatch")
        result=qualify(obs,stamp.available_ms,account_id=baseline.account_id,
                       max_age_ms=10000,previous=previous)
        if result!="qualified":
            return invalid(result)
        if obs.execution_id in seen:
            return invalid("execution_identity_reused")
        seen.add(obs.execution_id)
        previous=obs
    with localcontext(Context(prec=80)):
        total=sum((obs.cost_usd for obs in observations),Decimal(0))
        units=sum(obs.units for obs in observations)
        per_unit=total/units
        ratio=per_unit/baseline.cost_per_unit
        breached=total>=2*baseline.cost_per_unit*units
    return CostAssessment("breached" if breached else "within_limits",
                          "cost_drift" if breached else "cost_within_limits",
                          len(observations),per_unit,ratio)
