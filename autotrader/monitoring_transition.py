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
    if (baseline.account_id!=initial.account_id or baseline.day_start_ms<initial.day_start_ms
            or baseline.peak_equity<initial.peak_equity
            or (baseline.day_start_ms==initial.day_start_ms and replace(baseline,peak_equity=initial.peak_equity)!=initial)):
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


def advance_cost(config, state, observation, now_ms, *, previous=None):
    """Pure cost checkpoint transition; global deduplication belongs to the store."""
    from .stand_down_observations import CostObservation
    from .stand_down_baselines import qualify
    if type(config) is not MonitoringConfig or type(state) is not MonitoringState:
        raise ValueError("typed monitoring context required")
    if state.config_sha256!=config.sha256 or state.baseline.account_id!=config.cost.account_id:
        raise ValueError("configuration mismatch")
    if type(observation) is not CostObservation:
        raise ValueError("typed cost observation required")
    baseline=config.cost
    if observation.definition_sha256!=baseline.definition_sha256:
        raise ValueError("cost definition mismatch")
    if observation.stamp.observed_ms<=baseline.available_ms:
        raise ValueError("cost baseline must precede observation")
    if state.cost_sequence is None:
        if previous is not None:
            raise ValueError("unexpected previous cost observation")
    elif (type(previous) is not CostObservation
          or previous.stamp.sequence!=state.cost_sequence
          or previous.stamp.account_id!=baseline.account_id):
        raise ValueError("previous cost checkpoint mismatch")
    reason=qualify(observation,now_ms,account_id=baseline.account_id,
                   max_age_ms=config.policy.max_age_ms,previous=previous)
    if reason!="qualified":
        raise ValueError("inconclusive cost: "+reason)
    return replace(state,cost_sequence=observation.stamp.sequence,
                   event_count=state.event_count+1)
