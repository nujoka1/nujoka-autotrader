"""Synthetic decision-to-risk boundary. No dispatch authority."""
from dataclasses import dataclass
from decimal import Decimal
from .decision_engine import ResearchDecision
from .risk_gate import Snapshot, Policy, Decision, assess, reject


@dataclass(frozen=True)
class ResearchAdmission:
    candidate_id: str | None
    asof_ms: int
    risk: Decision

    @property
    def trading_authorized(self):
        return False


def assess_research_decision(decision, snapshot, policy):
    """Hypothetical sizing only; caller-supplied objects are not authenticated.

    A common clock is necessary but does not establish quote identity,
    account authenticity, or a candidate-specific stop/cost contract.
    """
    if (type(decision) is not ResearchDecision or type(snapshot) is not Snapshot
            or type(policy) is not Policy):
        raise ValueError("typed admission inputs required")
    now = decision.context.asof_ms
    def deny(reason):
        return ResearchAdmission(None, now, reject(reason))
    if type(snapshot.now_ms) is not int or snapshot.now_ms != now:
        return deny("decision_clock_mismatch")
    ranking = decision.ranking
    if (decision.status != "research_ranked" or ranking is None
            or ranking.status != "research_ranked" or not ranking.ranked_candidates):
        return deny("no_ranked_opportunity")
    context = decision.context
    if (context.calendar.status != "clear"
            or context.conditions.status != "observations_ready"
            or context.conditions.data_issues or context.conditions.stress_flags
            or context.session.weekend_proxy or context.session.weekly_transition_proxy
            or context.session.daily_rollover_proxy or not context.session.clock_sessions):
        return deny("context_not_admissible")
    if (type(snapshot.bid) is not Decimal or type(snapshot.ask) is not Decimal
            or not snapshot.bid.is_finite() or not snapshot.ask.is_finite()):
        return deny("invalid_quote")
    quote = context.conditions.quote
    if (quote is None
            or snapshot.bid != Decimal(quote.bid_points)/100000
            or snapshot.ask != Decimal(quote.ask_points)/100000
            or type(snapshot.quote_ms) is not int
            or snapshot.quote_ms != min(quote.bid_ms, quote.ask_ms)):
        return deny("quote_identity_mismatch")
    if (snapshot.ask-snapshot.bid)*100000 != context.conditions.spread_points:
        return deny("spread_context_mismatch")
    # Until candidate-specific stops and quote/account provenance are bound,
    # do not expose positive hypothetical sizing through this boundary.
    risk = assess(snapshot, policy)
    if not risk.allowed:
        return ResearchAdmission(None, now, risk)
    return deny("candidate_risk_binding_unverified")
