"""Offline opportunity evidence contract. No execution authority."""
from dataclasses import dataclass
from datetime import datetime, timezone
import re

START = datetime(2016, 12, 1, tzinfo=timezone.utc)
END = datetime(2025, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class OpportunityEvidence:
    """Externally supplied estimates, not independently verified statistics.

    All return and cost estimates use integer EUR/USD price points
    (one point = 0.00001) per trade, at a common evaluation horizon.
    The gross lower bound and cost upper bound must be jointly justified
    by the external evaluation protocol; this contract cannot prove that.
    """
    candidate_id: str
    strategy_sha256: str
    config_sha256: str
    dataset_sha256: str
    evaluation_sha256: str
    protocol_sha256: str
    evaluation_start: datetime
    evaluation_end: datetime
    available_at: datetime
    horizon_bars: int
    trade_count: int
    gross_mean_points: int
    gross_lower_points: int
    cost_mean_points: int
    cost_upper_points: int
    downside_loss_points: int
    regime_id: str

    def __post_init__(self):
        for value in (self.candidate_id, self.regime_id):
            if type(value) is not str or not re.fullmatch(
                    r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}", value):
                raise ValueError("invalid evidence identifier")
        for value in (self.strategy_sha256, self.config_sha256,
                      self.dataset_sha256, self.evaluation_sha256,
                      self.protocol_sha256):
            if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
                raise ValueError("invalid evidence digest")
        for stamp in (self.evaluation_start, self.evaluation_end, self.available_at):
            if type(stamp) is not datetime or stamp.tzinfo is not timezone.utc:
                raise ValueError("explicit UTC required")
        if not START <= self.evaluation_start < self.evaluation_end <= self.available_at < END:
            raise ValueError("invalid development evidence chronology")
        for value in (self.horizon_bars, self.trade_count, self.gross_mean_points,
                      self.gross_lower_points, self.cost_mean_points,
                      self.cost_upper_points, self.downside_loss_points):
            if type(value) is not int or abs(value) > 10**12:
                raise ValueError("bounded integer evidence required")
        if self.horizon_bars <= 0 or self.trade_count <= 0:
            raise ValueError("positive horizon and sample required")
        if not self.gross_lower_points <= self.gross_mean_points:
            raise ValueError("gross bound exceeds estimate")
        if not 0 <= self.cost_mean_points <= self.cost_upper_points:
            raise ValueError("invalid cost bounds")
        if self.downside_loss_points < 0:
            raise ValueError("loss magnitude must be nonnegative")

    @property
    def trading_authorized(self):
        return False
