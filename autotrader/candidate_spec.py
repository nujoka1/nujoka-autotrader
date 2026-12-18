"""Research candidate identities, not approved trading strategies."""
from dataclasses import dataclass, asdict
from .experiment_registry import identity

@dataclass(frozen=True)
class Candidate:
    name: str
    timeframe_minutes: int
    window: int
    hypothesis: str

def candidates():
    return (
        Candidate("cash", 60, 0, "No exposure is the opportunity-cost control."),
        Candidate("trend", 60, 20, "Directional persistence may survive execution costs."),
        Candidate("trend", 240, 20, "Slower directional persistence may reduce turnover."),
        Candidate("breakout", 60, 20, "Range expansion may precede directional continuation."),
        Candidate("reversion", 60, 20, "Price deviations may reverse toward a trailing mean."),
    )

def candidate_id(candidate):
    if not isinstance(candidate, Candidate) or candidate not in candidates():
        raise ValueError("candidate outside proposed baseline set")
    return identity({"schema": "baseline_hypothesis_v1", **asdict(candidate)})
