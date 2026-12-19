"""Deterministic research ranking of comparable supplied evidence."""
from dataclasses import dataclass

from .opportunity_evidence import OpportunityEvidence
from .opportunity_gate import OpportunityPolicy, assess_opportunity


@dataclass(frozen=True)
class Ranking:
    status: str
    reason: str
    ranked_candidates: tuple[str, ...] = ()
    assessments: tuple = ()

    @property
    def trading_authorized(self):
        return False


def rank_opportunities(evidence, as_of, policy, *, observed_regime,
                       conditions_status, calendar_status):
    """Rank conservative net points per trade, not portfolio returns.

    All estimates are assertions; this is not a statistical selection test.
    Exact ties are ordered by candidate ID for reproducibility, not superiority.
    """
    if type(evidence) is not tuple or len(evidence) > 1000:
        raise ValueError("bounded immutable candidate collection required")
    if type(policy) is not OpportunityPolicy:
        raise ValueError("typed policy required")
    if not all(type(item) is OpportunityEvidence for item in evidence):
        raise ValueError("typed evidence required")
    if len({item.candidate_id for item in evidence}) != len(evidence):
        raise ValueError("duplicate candidate identity")
    if not evidence:
        return Ranking("abstain", "no_candidates")
    assessments = tuple(assess_opportunity(
        item, as_of, policy, observed_regime=observed_regime,
        conditions_status=conditions_status, calendar_status=calendar_status)
        for item in sorted(evidence, key=lambda item: item.candidate_id))
    by_id = {item.candidate_id: item for item in evidence}
    eligible = tuple(a for a in assessments if a.status == "screen_pass"
                     and a.conservative_net_points > 0)
    if not eligible:
        return Ranking("abstain", "cash_benchmark", assessments=assessments)
    def comparison_key(item):
        return (item.dataset_sha256, item.protocol_sha256,
                item.evaluation_start, item.evaluation_end,
                item.horizon_bars, item.regime_id)
    if len({comparison_key(by_id[a.candidate_id]) for a in eligible}) != 1:
        return Ranking("abstain", "incomparable_evidence", assessments=assessments)
    ordered = sorted(eligible, key=lambda a: (
        -a.conservative_net_points,
        by_id[a.candidate_id].downside_loss_points,
        a.candidate_id))
    return Ranking("research_ranked", "positive_comparable_supplied_bounds",
                   tuple(a.candidate_id for a in ordered), assessments)
