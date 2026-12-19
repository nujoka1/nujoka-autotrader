"""Pure offline rollover contract; persistence integration is separate."""
from dataclasses import dataclass, replace
from .monitoring_contract import MonitoringConfig, MonitoringState
from .stand_down_baselines import EquityBaseline, DAY_MS, qualify
from .stand_down_observations import EquityObservation

@dataclass(frozen=True)
class RolloverEvidence:
    observation: EquityObservation
    assessed_ms: int

def advance_rollover(config, state, evidence, *, previous):
    if type(config) is not MonitoringConfig or type(state) is not MonitoringState or type(evidence) is not RolloverEvidence:
        raise ValueError("typed rollover context required")
    if state.config_sha256!=config.sha256 or state.baseline.account_id!=config.equity.account_id:
        raise ValueError("configuration mismatch")
    obs=evidence.observation
    if type(obs) is not EquityObservation or type(previous) is not EquityObservation or state.equity_sequence!=previous.stamp.sequence:
        raise ValueError("missing prior equity checkpoint")
    boundary=state.baseline.day_start_ms+DAY_MS
    if obs.stamp.observed_ms!=boundary or previous.stamp.observed_ms>=boundary:
        raise ValueError("exact next UTC boundary required")
    if not boundary<=evidence.assessed_ms<boundary+DAY_MS:
        raise ValueError("invalid rollover assessment time")
    reason=qualify(obs,evidence.assessed_ms,account_id=config.equity.account_id,
                   max_age_ms=config.policy.max_age_ms,previous=previous)
    if reason!="qualified" or obs.equity_usd<=0:
        raise ValueError("unqualified rollover evidence")
    baseline=EquityBaseline(config.equity.account_id,boundary,obs.equity_usd,
                           max(state.baseline.peak_equity,obs.equity_usd),
                           obs.stamp.available_ms,obs.stamp.source_sha256)
    return replace(state,baseline=baseline,equity_sequence=obs.stamp.sequence,
                   event_count=state.event_count+1)
