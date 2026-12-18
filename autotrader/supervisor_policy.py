"""Pure supervision policy for a future independent process; no broker access."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Heartbeats:
    runtime_ms: int
    quote_received_ms: int
    account_received_ms: int
    supervisor_ms: int

def entry_blockers(now_ms, beats, *, max_age_ms=2000):
    """All timestamps must use the same host monotonic clock and boot epoch."""
    if type(now_ms) is not int or now_ms < 0 or type(max_age_ms) is not int or not 0 < max_age_ms <= 2000:
        return ("invalid_clock_or_policy",)
    if not isinstance(beats, Heartbeats):
        return ("missing_heartbeats",)
    issues = []
    for name in ("runtime_ms", "quote_received_ms", "account_received_ms", "supervisor_ms"):
        stamp = getattr(beats, name)
        if type(stamp) is not int or not 0 <= stamp <= now_ms:
            issues.append("invalid_" + name)
        elif now_ms - stamp >= max_age_ms:
            issues.append("stale_" + name)
    return tuple(issues)
