"""Explicit synthetic EURUSD/USD loss envelope; no broker calibration."""
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from .risk_gate import Decision, Snapshot, Policy, _assess, reject
from .sizing import exact, decimal_exact

POINTS_PER_PRICE = 100_000
MAX_COMPONENT_POINTS = 100_000  # defensive input bound, not a chosen cost


@dataclass(frozen=True)
class CostEnvelope:
    # Baseline debits in quote-price points per base unit; both legs explicit.
    entry_slippage_points: int
    exit_slippage_points: int
    commission_points: int
    financing_debit_points: int
    # Additional adverse stress above baseline, not the actual observed spread.
    spread_widening_points: int
    extra_slippage_points: int
    stop_gap_points: int
    # Flat USD debits in addition to per-unit components, no credits for sizing.
    fixed_commission_usd: Decimal
    fixed_financing_usd: Decimal

    def __post_init__(self):
        for name,v in vars(self).items():
            if name.endswith("_points"):
                if type(v) is not int or not 0<=v<=MAX_COMPONENT_POINTS:
                    raise ValueError("invalid cost component points")
            elif exact(v)<0:
                raise ValueError("nonnegative fixed USD debit required")

    @property
    def base_extra(self):
        return Fraction(self.entry_slippage_points+self.exit_slippage_points
                        +self.commission_points+self.financing_debit_points,POINTS_PER_PRICE)

    @property
    def additional_loss(self):
        return Fraction(self.spread_widening_points+self.extra_slippage_points
                        +self.stop_gap_points,POINTS_PER_PRICE)

    @property
    def fixed_cost(self):
        return exact(self.fixed_commission_usd)+exact(self.fixed_financing_usd)


@dataclass(frozen=True)
class StressAssessment:
    risk: Decision
    baseline_extra_per_unit: Decimal | None = None
    additive_stress_per_unit: Decimal | None = None
    fixed_debit_usd: Decimal | None = None

    @property
    def stressed_loss_usd(self):
        return self.risk.planned_loss if self.risk.allowed else None

    @property
    def research_accepted(self):
        return False

    @property
    def trading_authorized(self):
        return False


def assess_stressed(snapshot, policy, envelope, *, symbol, account_currency):
    """Re-run exact sizing with an explicitly supplied adverse loss envelope.

    Existing quote spread/stop are already counted by the gate. Widening,
    additional slippage and stop gap are increments, so spread is not double
    counted. Fixed debits reduce the loss budget and pre-entry free margin.
    No assumed credit or risk-limit relaxation. No conversion to other account
    currencies, broker lot metadata, dynamic margin or guaranteed loss cap.
    """
    if (type(symbol) is not str or type(account_currency) is not str
            or symbol!="EURUSD" or account_currency!="USD"):
        return StressAssessment(reject("unsupported_symbol_or_currency"))
    if (type(snapshot) is not Snapshot or type(policy) is not Policy
            or type(envelope) is not CostEnvelope):
        return StressAssessment(reject("invalid_stress_contract"))
    try:
        if exact(snapshot.extra_cost_per_unit)!=envelope.base_extra:
            return StressAssessment(reject("cost_contract_mismatch"))
        r=_assess(snapshot,policy,additional_loss=envelope.additional_loss,
                  fixed_cost=envelope.fixed_cost)
        return StressAssessment(r,decimal_exact(envelope.base_extra),
                                decimal_exact(envelope.additional_loss),
                                decimal_exact(envelope.fixed_cost))
    except (ValueError,ArithmeticError):
        return StressAssessment(reject("invalid_stress_contract"))
