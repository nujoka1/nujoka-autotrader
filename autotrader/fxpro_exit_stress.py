"""Additional pre-entry stress for generated continuous EURUSD cases only."""
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction

from .pullback_execution import PRICE_SCALE, Timing
from .risk_gate import Policy
from .sizing import decimal_exact, exact
from .stressed_sizing import CostEnvelope, assess_stressed


@dataclass(frozen=True)
class Allowance:
    gap_points: int
    latency_points: int
    exit_latency_ms: int


def allowance(costs, timing):
    """Fixed sensitivity assumptions, independent of the tape and exit outcome."""
    if type(costs) is not CostEnvelope or type(timing) is not Timing:
        raise ValueError("expected explicit fixture costs and timing")
    # Separate the first crossing from drift while waiting for a later quote.
    # Even with zero configured latency a later quote is required.
    intervals = max(1, (timing.exit_latency_ms + 99) // 100)
    return Allowance(max(100, costs.stop_gap_points), 5 * intervals, timing.exit_latency_ms)


@dataclass(frozen=True)
class Review:
    allowed: bool
    reason: str
    stressed_loss_usd: str | None


def check(snapshot, position, costs, timing, signed):
    """Veto a proposed size unless the additional stress admits the same size."""
    limits = allowance(costs, timing)
    if limits != signed:
        raise ValueError("changed exit stress assumptions")
    overlay = replace(costs, stop_gap_points=limits.gap_points + limits.latency_points)
    result = assess_stressed(snapshot, Policy(), overlay, symbol="EURUSD", account_currency="USD")
    if not result.risk.allowed:
        return Review(False, result.risk.reason, None)
    if result.risk.units != position.units:
        return Review(False, "size_mismatch", None)
    # Cross-check the incremental exposure at exactly the proposed volume.
    extra = overlay.stop_gap_points - costs.stop_gap_points
    expected = (exact(position.sizing.stressed_loss_usd)
                + exact(position.units) * Fraction(extra, PRICE_SCALE))
    if exact(result.stressed_loss_usd) != expected:
        raise ValueError("exit stress accounting mismatch")
    return Review(True, "hypothetical_only", str(decimal_exact(expected)))


def observed_stop(side, stop, first, fill_mark, fill, delay_ms, slip):
    """Signed adverse movement in quote points. Price improvement stays negative."""
    gap = side * (stop - first)
    drift = side * (first - fill_mark)
    total = side * (stop - fill)
    if (side not in (-1, 1) or gap < 0 or delay_ms < 0 or slip < 0
            or gap + drift + slip != total):
        raise ValueError("inconsistent stop execution")
    return dict(gap_points=gap, latency_move_points=drift, exit_slippage_points=slip,
                elapsed_ms=delay_ms, beyond_stop_points=total)


def outcome(limits, review, trade, stop):
    """Evaluate realized loss only after the protective exit and journal close."""
    if trade is None:
        return dict(loss_exceeded=None, stop=None, review_required=False)
    if review is None or not review.allowed or (trade.reason == "stop") != (stop is not None):
        raise ValueError("missing exit stress evidence")
    exceeded = -exact(trade.net_usd) > exact(Decimal(review.stressed_loss_usd))
    outside = stop is not None and (stop["gap_points"] > limits.gap_points
                                    or stop["latency_move_points"] > limits.latency_points
                                    or stop["elapsed_ms"] > limits.exit_latency_ms)
    return dict(loss_exceeded=exceeded, stop=stop, review_required=exceeded or outside)
