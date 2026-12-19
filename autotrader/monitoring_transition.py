"""Pure same-day equity transition. Explicit rollover is not yet supported."""
from dataclasses import replace
from .monitoring_contract import MonitoringConfig, MonitoringState
from .stand_down_observations import EquityObservation
from .stand_down_equity import assess_equity

def advance_equity(config, state, observation, now_ms, *, previous=None):
    if type(config) is not MonitoringConfig or type(state) is not MonitoringState:
        raise ValueError("typed monitoring context required")
    if state.config_sha256 != config.sha256:
        raise ValueError("configuration mismatch")
    baseline=state.baseline
    initial=config.equity
    if (replace(baseline,peak_equity=initial.peak_equity)!=initial
            or baseline.peak_equity<initial.peak_equity):
        raise ValueError("baseline continuity mismatch")
    if type(observation) is not EquityObservation:
        raise ValueError("typed equity observation required")
    if state.equity_sequence is None:
        if previous is not None:
            raise ValueError("unexpected previous observation")
    elif (type(previous) is not EquityObservation
          or previous.stamp.sequence!=state.equity_sequence
          or previous.stamp.account_id!=initial.account_id):
        raise ValueError("previous checkpoint mismatch")
    assessment=assess_equity(observation,baseline,now_ms,config.policy,previous=previous)
    if assessment.status not in ("within_limits","breached"):
        raise ValueError("inconclusive equity: "+",".join(assessment.reasons))
    updated=replace(state,baseline=replace(baseline,peak_equity=assessment.observed_peak),
                    equity_sequence=observation.stamp.sequence,event_count=state.event_count+1)
    return updated,assessment
