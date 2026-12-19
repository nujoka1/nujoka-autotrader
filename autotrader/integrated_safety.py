"""Offline diagnostic composition, never dispatch or release authority."""
from dataclasses import dataclass
from .supervisor_interlock import assess_worker
from .supervisor_recovery import assess_recovery
from .drift_admission import assess_admission as assess_drift

@dataclass(frozen=True)
class SafetyAssessment:
    worker_reason: str
    recovery_status: str
    reconciliation_required: bool
    drift_qualified: bool

    @property
    def trading_authorized(self):
        return False

    @property
    def flatten_authorized(self):
        return False

def assess_safety(directory,store,now,snapshot,policy):
    try:
        worker=assess_worker(directory,now,snapshot,policy)
        recovery=assess_recovery(directory,store,now)
        drift=assess_drift()
        return SafetyAssessment(worker.reason,recovery.status,
                                recovery.reconciliation_required,drift.qualified)
    except Exception:
        # Diagnostic boundary only: never convert a component failure into release.
        return SafetyAssessment("component_failure","assessment_unavailable",True,False)
