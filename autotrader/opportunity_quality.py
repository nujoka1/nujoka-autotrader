"""Offline economic screening; not statistical verification or order authority."""
from dataclasses import dataclass
from datetime import datetime, timezone

from .opportunity_evidence import OpportunityEvidence, START, END


@dataclass(frozen=True)
class EconomicAssessment:
    candidate_id: str
    status: str
    reason: str
    net_mean_points: int | None = None
    conservative_net_points: int | None = None

    @property
    def trading_authorized(self):
        return False


def assess_economics(evidence: OpportunityEvidence, as_of: datetime):
    """Screen supplied gross estimates against supplied all-in cost estimates.

    Positive results are economic screens only. Bounds, cost completeness,
    independence and historical availability require external verification.
    No additional spread or commission is deducted here.
    """
    if type(evidence) is not OpportunityEvidence:
        raise ValueError("typed opportunity evidence required")
    if (type(as_of) is not datetime or as_of.tzinfo is not timezone.utc
            or not START <= as_of < END):
        raise ValueError("development UTC assessment time required")
    if evidence.available_at > as_of:
        return EconomicAssessment(evidence.candidate_id, "abstain",
                                  "evidence_not_yet_available")
    mean = evidence.gross_mean_points - evidence.cost_mean_points
    lower = evidence.gross_lower_points - evidence.cost_upper_points
    if mean <= 0:
        status, reason = "reject", "nonpositive_net_mean"
    elif lower <= 0:
        status, reason = "abstain", "nonpositive_conservative_net"
    else:
        status, reason = "screen_pass", "positive_supplied_net_bounds"
    return EconomicAssessment(evidence.candidate_id, status, reason, mean, lower)
