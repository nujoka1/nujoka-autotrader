"""Offline diagnostic composition, never dispatch or release authority."""
from dataclasses import dataclass, asdict
from pathlib import Path
from .supervisor_health import Clock
from .supervisor_interlock import persist_halt
from .supervisor_runtime import publish
from .processing_lock import lock
from .supervisor_interlock import assess_worker
from .supervisor_recovery import assess_recovery
from .drift_admission import assess_admission as assess_drift

@dataclass(frozen=True)
class SafetyAssessment:
    worker_reason: str
    recovery_status: str
    reconciliation_required: bool
    drift_qualified: bool
    failed_component: str | None = None

    @property
    def trading_authorized(self):
        return False

    @property
    def flatten_authorized(self):
        return False

def assess_safety(directory,store,now,snapshot,policy):
    component="worker"
    try:
        worker=assess_worker(directory,now,snapshot,policy)
        component="recovery"
        recovery=assess_recovery(directory,store,now)
        component="drift"
        drift=assess_drift()
        return SafetyAssessment(worker.reason,recovery.status,
                                recovery.reconciliation_required,drift.qualified)
    except Exception:
        # Diagnostic boundary only: never convert a component failure into release.
        return SafetyAssessment("component_failure","assessment_unavailable",True,False,component)

def record_safety(directory,store,now,snapshot,policy):
    """Publish latest synthetic diagnostic; storage failure remains a denial."""
    if type(now) is not Clock:
        return SafetyAssessment("invalid_clock","assessment_unavailable",True,False)
    try:
        directory=Path(directory)
        persist_halt(directory,"integrated_safety_diagnostic")
        with lock(directory/"integrated-safety-owner"):
            result=assess_safety(directory,store,now,snapshot,policy)
            from .safety_journal import append
            sequence,head=append(directory,now,result)
            publish(directory/"integrated-safety.json",{
                "protocol":"integrated_safety_fixture_v1",
                "clock":asdict(now),"assessment":asdict(result),
                "journal_sequence":sequence,"journal_sha256":head,
                "trading_authorized":False,"flatten_authorized":False,
            })
            return result
    except Exception:
        return SafetyAssessment("component_failure","assessment_unavailable",True,False,"persistence")
