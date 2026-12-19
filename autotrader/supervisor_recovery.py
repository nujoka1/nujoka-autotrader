"""Worker-owned synthetic recovery diagnostics. No flatten or release authority."""
import sqlite3
from dataclasses import dataclass
from .fixture_execution_store import FixtureStore
from .supervisor_health import Clock
from .supervisor_interlock import halt_status

@dataclass(frozen=True)
class RecoveryAssessment:
    status: str
    reconciliation_required: bool

    @property
    def trading_authorized(self):
        return False

    @property
    def flatten_authorized(self):
        return False


def assess_recovery(directory, store, now):
    if type(now) is not Clock or type(store) is not FixtureStore:
        return RecoveryAssessment("invalid_context",True)
    if halt_status(directory)!="persistent_halt":
        return RecoveryAssessment("invalid_halt_evidence",True)
    try:
        if store.fresh_gross_flat(now.utc_ms):
            return RecoveryAssessment("synthetic_gross_flat_consistent_halted",False)
        return RecoveryAssessment("exposure_unresolved",True)
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError,AttributeError):
        return RecoveryAssessment("ledger_unavailable_or_invalid",True)
