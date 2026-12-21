"""Synthetic-only integration harness; no historical or broker access."""
import os
from .process_history import publish
from .candidate_spec import candidate_id
from .cost_accounting import net_usd
from .experiment_registry import identity
from .outlier_robustness import diagnose
from .trial_registry import register_trial, finish_trial, guard_trial_db, validate_spec
from .development_boundary import guard_new_report

def _jsonable(value):
    from decimal import Decimal
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k,v in value.items()}
    return value

def evaluate_fixture(db, spec, candidate, fixture):
    """Register before invoking the fixture producer; never authorize trading."""
    spec = validate_spec(spec)
    if "binding" in spec:
        raise ValueError("bound receipt requires the content-bound synthetic runner")
    cid = candidate_id(candidate)
    if spec.get("candidate") != cid or spec.get("hypothesis") != candidate.hypothesis:
        raise ValueError("candidate mismatch")
    db = guard_trial_db(db)
    trial = register_trial(db, spec)
    # A conflicting output is ambiguous evidence: leave the new receipt
    # pending and do not call the producer or overwrite an artifact.
    report_path = guard_new_report(db.parent / ("synthetic-" + trial + ".json"))
    try:
        trades = tuple(fixture())
        if candidate.name == "cash" and trades:
            raise ValueError("cash control cannot contain trades")
        values = tuple(net_usd(t) for t in trades)
        report = {"trial": trial, "candidate": cid, "synthetic_only": True,
                  "research_accepted": False, "trading_authorized": False,
                  "outcomes_usd": [str(v) for v in values],
                  "diagnostics": _jsonable(diagnose(values)) if values else None,
                  "closed_trades": len(values)}
    except (Exception, KeyboardInterrupt, SystemExit) as exc:
        # No publication has been attempted. If a report unexpectedly appeared,
        # leave the receipt pending rather than recording a contradictory outcome.
        guard_new_report(report_path)
        status = "failed" if isinstance(exc, Exception) else "aborted"
        finish_trial(db, trial, status, identity({"trial": trial, "error_type": type(exc).__name__}))
        raise
    # Any publication/fsync/finalization failure is ambiguous. Leave the
    # receipt for read-only pending inspection, never auto-retry the producer.
    report_path = guard_new_report(report_path)
    publish(report_path, report)
    fd = os.open(report_path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    finish_trial(db, trial, "completed", identity(report))
    return report
