"""Offline recovery assessment; consistency never authorizes trading."""
from dataclasses import dataclass
import sqlite3
from .monitoring_contract import MonitoringState
from .monitoring_store import recover

@dataclass(frozen=True)
class MonitoringRecovery:
    status: str
    state: MonitoringState | None = None

    @property
    def trading_authorized(self):
        return False

    @property
    def reconciliation_required(self):
        return True

def assess_recovery(directory, config):
    try:
        state,status=recover(directory,config)
        if status!="recovered_halted" or type(state) is not MonitoringState:
            return MonitoringRecovery("inconclusive")
        return MonitoringRecovery("consistent_halted",state)
    except (OSError,sqlite3.Error,ValueError,TypeError,RuntimeError,KeyError,AttributeError,OverflowError):
        return MonitoringRecovery("unavailable_or_invalid")
