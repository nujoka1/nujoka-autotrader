"""Synthetic-only integration harness; no historical or broker access."""
import os
from pathlib import Path
from .process_history import publish
from .candidate_spec import candidate_id
from .cost_accounting import net_usd
from .experiment_registry import identity
from .outlier_robustness import diagnose
from .trial_registry import register_trial, finish_trial

def _jsonable(value):
    from decimal import Decimal
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k,v in value.items()}
    return value

def evaluate_fixture(db, spec, candidate, fixture):
    """Register before invoking the fixture producer; never authorize trading."""
    cid = candidate_id(candidate)
    if spec.get("candidate") != cid or spec.get("hypothesis") != candidate.hypothesis:
        raise ValueError("candidate mismatch")
    trial = register_trial(db, spec)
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
    except Exception as exc:
        finish_trial(db, trial, "failed", identity({"trial": trial, "error_type": type(exc).__name__}))
        raise
    report_path = Path(db).parent / ("synthetic-" + trial + ".json")
    publish(report_path, report)
    fd = os.open(report_path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    finish_trial(db, trial, "completed", identity(report))
    return report
