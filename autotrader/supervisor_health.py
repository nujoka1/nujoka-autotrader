"""Pure synthetic supervisor health contract; no execution authority."""
from dataclasses import dataclass
from uuid import UUID


def boot_id(value):
    if type(value) is not str or str(UUID(value)) != value:
        raise ValueError("canonical boot UUID required")


def counter(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("invalid clock or sequence")


@dataclass(frozen=True)
class Clock:
    boot: str
    monotonic_ms: int
    utc_ms: int

    def __post_init__(self):
        boot_id(self.boot)
        counter(self.monotonic_ms)
        counter(self.utc_ms)


@dataclass(frozen=True)
class Heartbeat:
    clock: Clock
    sequence: int
    feed_progress_ms: int
    quote_utc_ms: int

    def __post_init__(self):
        if type(self.clock) is not Clock:
            raise ValueError("typed clock required")
        for value in (self.sequence,self.feed_progress_ms,self.quote_utc_ms):
            counter(value)
        if self.feed_progress_ms > self.clock.monotonic_ms:
            raise ValueError("future feed progress")


@dataclass(frozen=True)
class Health:
    healthy: bool
    reasons: tuple[str, ...]
    reconciliation_required: bool

    @property
    def trading_authorized(self):
        return False


def assess(now, heartbeat, previous=None):
    if type(now) is not Clock or type(heartbeat) is not Heartbeat:
        return Health(False,("missing_or_invalid_heartbeat",),True)
    if now.boot != heartbeat.clock.boot:
        return Health(False,("boot_mismatch",),True)
    elapsed=now.monotonic_ms-heartbeat.clock.monotonic_ms
    utc_elapsed=now.utc_ms-heartbeat.clock.utc_ms
    feed_age=now.monotonic_ms-heartbeat.feed_progress_ms
    quote_age=now.utc_ms-heartbeat.quote_utc_ms
    reasons=[]
    if elapsed<0 or utc_elapsed<0:
        reasons.append("clock_rollback_or_future")
    if abs(utc_elapsed-elapsed)>1000:
        reasons.append("clock_discontinuity")
    if elapsed>=5000:
        reasons.append("heartbeat_timeout")
    if heartbeat.quote_utc_ms>heartbeat.clock.utc_ms or not 0<=quote_age<=3000:
        reasons.append("quote_stale_or_future")
    if feed_age>=30000:
        reasons.append("feed_inactive")
    if previous is not None:
        if (type(previous) is not Heartbeat
                or previous.clock.boot!=heartbeat.clock.boot
                or heartbeat.sequence<=previous.sequence
                or heartbeat.clock.monotonic_ms<previous.clock.monotonic_ms
                or heartbeat.clock.utc_ms<previous.clock.utc_ms
                or heartbeat.feed_progress_ms<previous.feed_progress_ms
                or heartbeat.quote_utc_ms<previous.quote_utc_ms):
            reasons.append("heartbeat_regression")
        elif abs((heartbeat.clock.utc_ms-previous.clock.utc_ms)
                 -(heartbeat.clock.monotonic_ms-previous.clock.monotonic_ms))>1000:
            reasons.append("heartbeat_clock_discontinuity")
    return Health(not reasons,tuple(reasons),
                  feed_age>=120000 or bool(set(reasons)&{
                      "clock_rollback_or_future","clock_discontinuity",
                      "heartbeat_regression","heartbeat_timeout","heartbeat_clock_discontinuity"}))
