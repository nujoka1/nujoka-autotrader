"""Offline decision orchestration, never an order or risk authorization."""
from dataclasses import dataclass
from datetime import timedelta

from .decision_context import DecisionContext, derive_context
from .market_conditions import EPOCH
from .opportunity_ranking import Ranking, rank_opportunities
from .opportunity_gate import OpportunityPolicy
from .opportunity_evidence import OpportunityEvidence


@dataclass(frozen=True)
class ResearchDecision:
    context: DecisionContext
    status: str
    reason: str
    ranking: Ranking | None = None

    @property
    def trading_authorized(self):
        return False


def decide(asof_ms, *, conditions, sessions, calendar, evidence, policy):
    """Use a volatility-only regime vocabulary, not a trend classifier.

    Evidence regime IDs must explicitly use volatility:low, volatility:normal
    or volatility:high. This proposed vocabulary requires research validation.
    No externally supplied context or market-status override is accepted.
    """
    if type(policy) is not OpportunityPolicy:
        raise ValueError("typed opportunity policy required")
    if type(evidence) is not tuple or len(evidence) > 1000 or not all(
            type(item) is OpportunityEvidence for item in evidence):
        raise ValueError("bounded typed evidence required")
    context = derive_context(asof_ms, conditions=conditions, sessions=sessions,
                             calendar=calendar)
    def abstain(reason):
        return ResearchDecision(context, "abstain", reason)
    session = context.session
    if (session.weekend_proxy or session.weekly_transition_proxy
            or session.daily_rollover_proxy or not session.clock_sessions):
        return abstain("session_proxy_block")
    if context.calendar.status != "clear":
        return abstain("calendar_not_clear")
    observation = context.conditions
    if (observation.status != "observations_ready" or observation.data_issues
            or observation.stress_flags):
        return abstain("conditions_not_ready")
    if observation.volatility_band not in ("low", "normal", "high"):
        return abstain("volatility_regime_unknown")
    now = EPOCH + timedelta(milliseconds=asof_ms)
    available = tuple(item for item in evidence if item.available_at <= now)
    ranking = rank_opportunities(
        available, now, policy,
        observed_regime="volatility:" + observation.volatility_band,
        conditions_status=observation.status,
        calendar_status=context.calendar.status)
    if ranking.status != "research_ranked":
        return ResearchDecision(context, "abstain", ranking.reason, ranking)
    return ResearchDecision(context, "research_ranked", ranking.reason, ranking)
