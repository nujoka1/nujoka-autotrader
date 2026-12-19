"""Offline equity monitoring; never authorizes trading or rearm."""
from dataclasses import dataclass
from decimal import Decimal, localcontext, Context
from .stand_down_observations import EquityObservation
from .stand_down_baselines import EquityBaseline, DAY_MS, qualify
from .risk_gate import Policy

@dataclass(frozen=True)
class EquityAssessment:
    status: str
    reasons: tuple[str,...]
    daily_loss: Decimal | None = None
    drawdown: Decimal | None = None
    observed_peak: Decimal | None = None

    @property
    def stand_down_required(self):
        return self.status!="within_limits"

    @property
    def trading_authorized(self):
        return False

def assess_equity(observation, baseline, now_ms, policy=Policy(), *, previous=None):
    if type(observation) is not EquityObservation:
        return EquityAssessment("inconclusive",("invalid_equity_observation",))
    if type(baseline) is not EquityBaseline or type(policy) is not Policy:
        return EquityAssessment("inconclusive",("invalid_baseline_or_policy",))
    result=qualify(observation,now_ms,account_id=baseline.account_id,
                   max_age_ms=policy.max_age_ms,previous=previous)
    if result!="qualified":
        return EquityAssessment("inconclusive",(result,))
    if baseline.available_ms>observation.stamp.observed_ms:
        return EquityAssessment("inconclusive",("baseline_not_available_at_observation",))
    if baseline.day_start_ms!=now_ms//DAY_MS*DAY_MS or observation.stamp.observed_ms//DAY_MS*DAY_MS!=baseline.day_start_ms:
        return EquityAssessment("inconclusive",("utc_day_baseline_mismatch",))
    if previous is not None and previous.equity_usd>baseline.peak_equity:
        return EquityAssessment("inconclusive",("peak_baseline_regression",))
    equity=observation.equity_usd
    peak=max(baseline.peak_equity,equity)
    reasons=[]
    with localcontext(Context(prec=80)):
        daily=max(Decimal(0),(baseline.day_start_equity-equity)/baseline.day_start_equity)
        drawdown=max(Decimal(0),(peak-equity)/peak)
        if equity<=0:
            reasons.append("nonpositive_equity")
        if equity<=baseline.day_start_equity*(1-policy.daily_loss_fraction):
            reasons.append("daily_loss")
        if equity<=peak*(1-policy.drawdown_fraction):
            reasons.append("drawdown")
    return EquityAssessment("breached" if reasons else "within_limits",
                            tuple(reasons),daily,drawdown,peak)
