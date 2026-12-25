"""Pure, fail-closed hypothetical EUR/USD USD-account admission gate.
Not a broker adapter. No order submission, persistence or liquidation.
"""
from dataclasses import dataclass
from decimal import Decimal as D
from fractions import Fraction
from .sizing import exact, decimal_exact, floor_units, conservative_margin

@dataclass(frozen=True)
class Policy:
    risk_fraction:D=D(".0025")
    daily_loss_fraction:D=D(".01")
    drawdown_fraction:D=D(".05")
    max_units:D=D("10000")
    max_leverage:D=D("1")
    margin_reserve_fraction:D=D(".5")
    max_spread:D=D(".00030")
    max_age_ms:int=2000
    def __post_init__(self):
        for k,v in vars(self).items():
            if k!="max_age_ms" and (not isinstance(v,D) or not v.is_finite()):
                raise ValueError("finite Decimal policy required")
        if not (0<self.risk_fraction<=D(".01") and 0<self.daily_loss_fraction<=D(".05") and 0<self.drawdown_fraction<=D(".20") and self.max_units>0 and 1<=self.max_leverage<=30 and 0<=self.margin_reserve_fraction<1 and self.max_spread>=0 and type(self.max_age_ms) is int and 0<self.max_age_ms<=10000):
            raise ValueError("invalid policy")

@dataclass(frozen=True)
class Snapshot:
    equity:D
    day_start_equity:D
    peak_equity:D
    free_margin:D
    bid:D
    ask:D
    minimum_units:D
    step_units:D
    broker_max_units:D
    margin_rate:D
    stop_distance:D
    extra_cost_per_unit:D
    now_ms:int
    quote_ms:int
    account_ms:int
    reconciled:bool=False
    demo:bool=False
    halted:bool=True
    flat:bool=False

@dataclass(frozen=True)
class Decision:
    allowed:bool
    units:D
    reason:str
    planned_loss:D=D(0)
    estimated_margin:D=D(0)

def reject(reason):
    return Decision(False,D(0),reason)

def assess(s,policy=Policy()):
    """Ordinary nominal gate, preserving the existing assumptions."""
    return _assess(s,policy)


def _assess(s,policy,*,additional_loss=Fraction(0),fixed_cost=Fraction(0)):
    """Common exact arithmetic for nominal and explicit synthetic stress.

    additional_loss is USD/base-unit beyond the original spread/stop/cost.
    fixed_cost is an additional nonnegative round-trip USD debit, conservatively
    reserved upfront for margin/notional checks. Neither changes the policy.
    """
    if type(s) is not Snapshot or type(policy) is not Policy:
        return reject("invalid_snapshot")
    try:
        numbers={}
        for k,v in vars(s).items():
            if k in ("reconciled","demo","halted","flat"):
                if type(v) is not bool:
                    return reject("invalid_flags")
            elif k.endswith("_ms"):
                if type(v) is not int or v<0:
                    return reject("invalid_clock")
            else:
                numbers[k]=exact(v)
        if type(policy.max_age_ms) is not int or not 0<policy.max_age_ms<=10000:
            return reject("invalid_clock")
        p={k:exact(v) for k,v in vars(policy).items() if k!="max_age_ms"}
    except ValueError:
        return reject("invalid_numeric")
    if (type(additional_loss) is not Fraction or type(fixed_cost) is not Fraction
            or additional_loss<0 or fixed_cost<0):
        return reject("invalid_cost_stress")
    if not s.demo or not s.reconciled or s.halted or not s.flat:
        return reject("account_gate")
    if not (0<=s.now_ms-s.quote_ms<=policy.max_age_ms and 0<=s.now_ms-s.account_ms<=policy.max_age_ms):
        return reject("stale_or_future_state")
    e,day,peak,free=(numbers[k] for k in ("equity","day_start_equity","peak_equity","free_margin"))
    bid,ask=numbers["bid"],numbers["ask"]
    minimum,step,maximum=(numbers[k] for k in ("minimum_units","step_units","broker_max_units"))
    rate,stop,extra=(numbers[k] for k in ("margin_rate","stop_distance","extra_cost_per_unit"))
    if not (e>0 and day>0 and peak>=e and peak>=day and 0<=free<=e
            and 0<bid<=ask and 0<minimum<=maximum and step>0 and 0<rate<=1
            and stop>0 and extra>=0):
        return reject("invalid_limits")
    daily_floor=day*(1-p["daily_loss_fraction"])
    peak_floor=peak*(1-p["drawdown_fraction"])
    if e<=daily_floor:
        return reject("daily_loss")
    if e<=peak_floor:
        return reject("drawdown")
    spread=ask-bid
    if spread>p["max_spread"]:
        return reject("spread")
    loss_per_unit=stop+spread+extra+additional_loss
    margin_per_unit=ask*max(rate,1/p["max_leverage"])
    usable_margin=(free-fixed_cost)*(1-p["margin_reserve_fraction"])
    # Cap from the independent risk budget, remaining loss buffers, margin,
    # leverage and declared unit limits before flooring to the broker grid.
    loss_budget=min(e*p["risk_fraction"],e-daily_floor,e-peak_floor)
    if loss_budget<=fixed_cost or usable_margin<=0 or e<=fixed_cost:
        return reject("minimum_exceeds_budget")
    cap=min(p["max_units"],maximum,usable_margin/margin_per_unit,
            (e-fixed_cost)*p["max_leverage"]/ask,
            (loss_budget-fixed_cost)/loss_per_unit)
    units=floor_units(cap,step,minimum)
    if not units:
        return reject("minimum_exceeds_budget")
    loss=units*loss_per_unit+fixed_cost
    margin=units*margin_per_unit
    # Independent postconditions before returning positive hypothetical size.
    if (units<minimum or units%step or units>p["max_units"] or units>maximum
            or loss>loss_budget or margin>usable_margin
            or units*ask>(e-fixed_cost)*p["max_leverage"]):
        return reject("exact_constraint_violation")
    return Decision(True,decimal_exact(units),"hypothetical_only",
                    decimal_exact(loss),conservative_margin(margin,usable_margin))
