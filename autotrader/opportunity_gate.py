"""Research-only compatibility screening. No broker or execution authority."""
from dataclasses import dataclass
import re

from .opportunity_evidence import OpportunityEvidence
from .opportunity_quality import assess_economics


@dataclass(frozen=True)
class OpportunityPolicy:
    min_trades: int
    max_downside_points: int
    horizon_bars: int
    protocol_sha256: str

    def __post_init__(self):
        for value in (self.min_trades, self.max_downside_points, self.horizon_bars):
            if type(value) is not int or not 0 < value <= 10**12:
                raise ValueError("positive bounded integer policy required")
        if type(self.protocol_sha256) is not str or not re.fullmatch(
                r"[0-9a-f]{64}", self.protocol_sha256):
            raise ValueError("invalid protocol digest")


@dataclass(frozen=True)
class OpportunityAssessment:
    candidate_id: str
    status: str
    reason: str
    conservative_net_points: int | None = None

    @property
    def trading_authorized(self):
        return False


def assess_opportunity(evidence, as_of, policy, *, observed_regime,
                       conditions_status, calendar_status):
    """Screen asserted observations and evidence, not authenticated inputs.

    The caller must establish causal provenance for market observations,
    protocol approval, sample independence and downside estimates.
    A passing screen is not permission to trade.
    """
    if type(evidence) is not OpportunityEvidence or type(policy) is not OpportunityPolicy:
        raise ValueError("typed evidence and policy required")
    economic = assess_economics(evidence, as_of)

    def result(status, reason):
        return OpportunityAssessment(evidence.candidate_id, status, reason,
                                     economic.conservative_net_points)

    if economic.status != "screen_pass":
        return result(economic.status, economic.reason)
    if evidence.protocol_sha256 != policy.protocol_sha256:
        return result("abstain", "protocol_mismatch")
    if evidence.horizon_bars != policy.horizon_bars:
        return result("abstain", "horizon_mismatch")
    if conditions_status != "observations_ready":
        return result("abstain", "market_conditions_not_ready")
    if calendar_status != "clear":
        return result("abstain", "calendar_not_clear")
    if type(observed_regime) is not str or observed_regime in ("", "unknown", "unverified"):
        return result("abstain", "unknown_regime")
    if observed_regime != evidence.regime_id:
        return result("abstain", "regime_mismatch")
    if evidence.trade_count < policy.min_trades:
        return result("abstain", "insufficient_sample")
    if evidence.downside_loss_points > policy.max_downside_points:
        return result("reject", "downside_exceeds_policy")
    return result("screen_pass", "supplied_evidence_passes_policy")
