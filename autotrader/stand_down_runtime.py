"""Deny-only monitoring composition. No dispatch, flatten or rearm."""
from dataclasses import dataclass
import sqlite3
from .supervisor_health import Clock, Health
from .supervisor_interlock import persist_halt
from .supervisor_faults import record_fault
from .stand_down_equity import assess_equity
from .stand_down_cost import assess_cost
from .risk_gate import Policy

@dataclass(frozen=True)
class MonitoringResult:
    reasons: tuple[str,...]
    halt_persisted: bool
    fault_recorded: bool

    @property
    def trading_authorized(self):
        return False

    @property
    def stand_down_required(self):
        return True

def monitor_fixture(directory, clock, equity, equity_baseline, costs, cost_baseline,
                    *, policy=Policy(), previous=None):
    """Assess supplied synthetic evidence; persist halt before fault history."""
    if type(clock) is not Clock:
        return MonitoringResult(("invalid_clock",),False,False)
    e=assess_equity(equity,equity_baseline,clock.utc_ms,policy,previous=previous)
    c=assess_cost(costs,cost_baseline,clock.utc_ms)
    reasons=tuple("equity:"+r for r in e.reasons)
    if c.stand_down_required:
        reasons+=("cost:"+c.reason,)
    if getattr(equity_baseline,"account_id",None)!=getattr(cost_baseline,"account_id",None):
        reasons+=("monitoring_account_mismatch",)
    try:
        persist_halt(directory,reasons[0] if reasons else "offline_monitoring")
    except (OSError,ValueError,TypeError,RuntimeError,sqlite3.Error):
        return MonitoringResult(reasons+("halt_persistence_failed",),False,False)
    if not reasons:
        return MonitoringResult((),True,False)
    try:
        record_fault(directory,clock,Health(False,reasons,True))
    except (OSError,ValueError,TypeError,RuntimeError,sqlite3.Error):
        return MonitoringResult(reasons+("fault_record_failed",),True,False)
    return MonitoringResult(reasons,True,True)
