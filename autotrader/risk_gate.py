"""Pure, fail-closed hypothetical EUR/USD USD-account admission gate.
Not a broker adapter. No order submission, persistence or liquidation.
"""
from dataclasses import dataclass
from decimal import Decimal as D
from .sizing import size_units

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
    if not isinstance(s,Snapshot) or not isinstance(policy,Policy):
        return reject("invalid_snapshot")
    for k,v in vars(s).items():
        if k in ("reconciled","demo","halted","flat"):
            if type(v) is not bool:
                return reject("invalid_flags")
        elif k.endswith("_ms"):
            if type(v) is not int or v<0:
                return reject("invalid_clock")
        elif not isinstance(v,D) or not v.is_finite():
            return reject("invalid_numeric")
    if not s.demo or not s.reconciled or s.halted or not s.flat:
        return reject("account_gate")
    if not (0<=s.now_ms-s.quote_ms<=policy.max_age_ms and 0<=s.now_ms-s.account_ms<=policy.max_age_ms):
        return reject("stale_or_future_state")
    if not (s.equity>0 and s.day_start_equity>0 and s.peak_equity>=s.equity and s.peak_equity>=s.day_start_equity and 0<=s.free_margin<=s.equity and 0<s.bid<=s.ask and 0<s.minimum_units<=s.broker_max_units and s.step_units>0 and 0<s.margin_rate<=1 and s.stop_distance>0 and s.extra_cost_per_unit>=0):
        return reject("invalid_limits")
    if s.equity<=s.day_start_equity*(1-policy.daily_loss_fraction):
        return reject("daily_loss")
    if s.equity<=s.peak_equity*(1-policy.drawdown_fraction):
        return reject("drawdown")
    spread=s.ask-s.bid
    if spread>policy.max_spread:
        return reject("spread")
    loss_per_unit=s.stop_distance+spread+s.extra_cost_per_unit
    # Conservative notional at ask for either direction.
    margin_per_unit=s.ask*max(s.margin_rate,1/policy.max_leverage)
    usable_margin=s.free_margin*(1-policy.margin_reserve_fraction)
    cap=min(policy.max_units,s.broker_max_units,usable_margin/margin_per_unit,
            s.equity*policy.max_leverage/s.ask)
    # Also prevent nominal planned risk from exhausting remaining loss buffers.
    buffer=min(s.equity-s.day_start_equity*(1-policy.daily_loss_fraction),
               s.equity-s.peak_equity*(1-policy.drawdown_fraction))
    cap=min(cap,buffer/loss_per_unit)
    if cap<s.minimum_units:
        return reject("minimum_exceeds_budget")
    units=size_units(s.equity,policy.risk_fraction,s.stop_distance,spread+s.extra_cost_per_unit,s.step_units,s.minimum_units,cap)
    if not units:
        return reject("minimum_exceeds_budget")
    return Decision(True,units,"hypothetical_only",units*loss_per_unit,units*margin_per_unit)
