"""Offline safety latch. No automatic rearm or trading authorization."""
from dataclasses import dataclass
from pathlib import Path
from .processing_lock import lock
from .supervisor_runtime import publish
from .supervisor_process import read_bounded
from .supervisor_health import Clock


@dataclass(frozen=True)
class InterlockDecision:
    allowed: bool
    reason: str

    @property
    def trading_authorized(self):
        return False


def persist_halt(directory, reason):
    if type(reason) is not str or not 1<=len(reason)<=128:
        raise ValueError("invalid halt reason")
    directory=Path(directory)
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    with lock(directory/"interlock-owner"):
        if halt_status(directory)=="persistent_halt":
            return
        if (directory/"halt.json").exists() or (directory/"halt.json").is_symlink():
            raise ValueError("invalid existing halt record; preserve for inspection")
        publish(directory/"halt.json",{
            "protocol":"supervisor_halt_v1","halted":True,
            "reason":reason,"trading_authorized":False,
        })


def halt_status(directory):
    try:
        data=read_bounded(Path(directory)/"halt.json")
        if (type(data) is dict and set(data)=={"protocol","halted","reason","trading_authorized"}
                and data["protocol"]=="supervisor_halt_v1"
                and data["halted"] is True and data["trading_authorized"] is False
                and type(data["reason"]) is str and 1<=len(data["reason"])<=128):
            return "persistent_halt"
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        pass
    return "missing_or_invalid_halt_state"


def assess_admission(directory, now):
    """Deny every path until a separately authorized release protocol exists."""
    if type(now) is not Clock:
        return InterlockDecision(False,"invalid_clock")
    reason=halt_status(directory)
    if reason!="persistent_halt":
        return InterlockDecision(False,reason)
    return InterlockDecision(False,"persistent_halt")


def assess_worker(directory, now, snapshot, policy):
    """Diagnostic composition only; never returns an authorized admission."""
    from .supervisor_process import publication_fresh
    from .risk_gate import assess, Snapshot, Policy
    if type(now) is not Clock:
        return InterlockDecision(False,"invalid_clock")
    path=Path(directory)/"health.json"
    if not publication_fresh(path,now):
        return InterlockDecision(False,"supervisor_missing_or_stale")
    try:
        data=read_bounded(path)
        health=data["health"]
        if (type(health) is not dict or health["healthy"] is not True
                or health["reasons"]!=[] or health["reconciliation_required"] is not False):
            return InterlockDecision(False,"supervisor_unhealthy")
        # Revalidate the same publication snapshot, not a separate file read.
        stamp=Clock(**data["clock"])
        elapsed=now.monotonic_ms-stamp.monotonic_ms
        wall=now.utc_ms-stamp.utc_ms
        if (data["protocol"]!="supervisor_fixture_v1"
                or data["halted"] is not True or data["trading_authorized"] is not False
                or stamp.boot!=now.boot or not 0<=elapsed<5000
                or not 0<=wall<5000 or abs(wall-elapsed)>1000):
            return InterlockDecision(False,"supervisor_invalid")
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return InterlockDecision(False,"supervisor_invalid")
    if type(snapshot) is not Snapshot or type(policy) is not Policy or snapshot.now_ms!=now.utc_ms:
        return InterlockDecision(False,"risk_context_mismatch")
    risk=assess(snapshot,policy)
    if not risk.allowed:
        return InterlockDecision(False,"risk:"+risk.reason)
    return assess_admission(directory,now)
