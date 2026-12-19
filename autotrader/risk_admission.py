"""Synthetic decision-to-risk boundary. No dispatch authority."""
from dataclasses import dataclass
from decimal import Decimal
from .decision_engine import ResearchDecision, decide
from .candidate_risk import CandidateRisk, matches
from .market_conditions import EPOCH, TimedQuote
from datetime import timedelta
from .risk_gate import Snapshot, Policy, Decision, assess, reject


@dataclass(frozen=True)
class ResearchAdmission:
    candidate_id: str | None
    asof_ms: int
    risk: Decision
    research_decision: ResearchDecision | None = None

    @property
    def trading_authorized(self):
        return False


def _assess_research_decision(decision, snapshot, policy, *, contract=None, evidence=None, quote=None):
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
    observed_quote = context.conditions.quote
    if (type(quote) is not TimedQuote or quote != observed_quote
            or snapshot.bid != Decimal(quote.bid_points)/100000
            or snapshot.ask != Decimal(quote.ask_points)/100000
            or type(snapshot.quote_ms) is not int
            or snapshot.quote_ms != min(quote.bid_ms, quote.ask_ms)):
        return deny("quote_identity_mismatch")
    if (snapshot.ask-snapshot.bid)*100000 != context.conditions.spread_points:
        return deny("spread_context_mismatch")
    selected = ranking.ranked_candidates[0]
    if (type(contract) is not CandidateRisk or evidence is None
            or evidence.candidate_id != selected
            or not matches(contract, evidence, snapshot)):
        return deny("candidate_risk_binding_unverified")
    risk = assess(snapshot, policy)
    if not risk.allowed:
        return ResearchAdmission(None, now, risk)
    return ResearchAdmission(selected, now, risk)


def assess_research_decision(decision, snapshot, policy):
    """Legacy caller-supplied decision path remains fail-closed."""
    return _assess_research_decision(decision, snapshot, policy)


def admit_fixture(asof_ms, *, conditions, sessions, calendar, evidence,
                  opportunity_policy, snapshot, risk_policy, contract, quote):
    """Derive the research decision internally; admit hypothetical sizing only."""
    decision = decide(asof_ms, conditions=conditions, sessions=sessions,
                      calendar=calendar, evidence=evidence, policy=opportunity_policy)
    selected = None
    if decision.ranking is not None and decision.ranking.ranked_candidates:
        candidate_id = decision.ranking.ranked_candidates[0]
        now = EPOCH + timedelta(milliseconds=asof_ms)
        eligible = tuple(item for item in evidence
                         if item.available_at <= now and item.candidate_id == candidate_id)
        if len(eligible) == 1:
            selected = eligible[0]
    result = _assess_research_decision(decision, snapshot, risk_policy,
                                     contract=contract, evidence=selected, quote=quote)
    return ResearchAdmission(result.candidate_id, result.asof_ms, result.risk, decision)
