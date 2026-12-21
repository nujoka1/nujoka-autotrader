"""AT-M001/M002: offline causal setup hypotheses, never order intents.

All OHLC prices are EUR/USD doubled quote points (mid = bid + ask).
Only explicit closed, available bars enter the state machine. No file,
broker, calendar or runtime access is provided here.
"""
from collections import deque
from dataclasses import asdict, dataclass
from datetime import date
from fractions import Fraction
from hashlib import sha256
import json

from .development_boundary import START, END
from .tick_execution import Tick

MINUTE_MS = 60_000
START_MS = (START - date(1970, 1, 1)).days * 86_400_000
END_MS = (END - date(1970, 1, 1)).days * 86_400_000


@dataclass(frozen=True)
class PullbackHypothesis:
    atr_bars: int = 14
    impulse_bars: int = 15
    impulse_atr: int = 3
    max_pullback_bars: int = 5
    retrace_num: int = 1
    retrace_den: int = 2
    impulse_tail_bars: int = 3
    trigger_bars: int = 3
    entry_buffer_x2: int = 4
    stop_buffer_x2: int = 6
    min_distance_x2: int = 60
    max_distance_x2: int = 300


# One proposed hypothesis, not a grid or an accepted trial.
SPEC = PullbackHypothesis()
PROTOCOL = "eurusd_momentum_pullback_setup_v1"
SPEC_SHA256 = sha256(json.dumps(
    {"protocol": PROTOCOL, "price_scale": 200_000, "spec": asdict(SPEC)},
    sort_keys=True, separators=(",", ":"),
).encode()).hexdigest()


def _dev_time(stamp):
    if type(stamp) is not int or not START_MS <= stamp < END_MS:
        raise ValueError("development UTC milliseconds required")


def _validate_window(open_ms, available_ms, period):
    _dev_time(open_ms)
    _dev_time(available_ms)
    if type(period) is not int or period not in (1, 5):
        raise ValueError("M1 or M5 required")
    width = period * MINUTE_MS
    if open_ms % width or available_ms < open_ms + width:
        raise ValueError("bar must be aligned and completed before availability")


@dataclass(frozen=True)
class CompletedMid:
    open_ms: int
    available_ms: int
    period: int
    open_x2: int
    high_x2: int
    low_x2: int
    close_x2: int
    tick_count: int

    def __post_init__(self):
        _validate_window(self.open_ms, self.available_ms, self.period)
        prices = (self.open_x2, self.high_x2, self.low_x2, self.close_x2)
        if (any(type(p) is not int for p in prices)
                or not 0 < self.low_x2 <= min(self.open_x2, self.close_x2)
                or not max(self.open_x2, self.close_x2) <= self.high_x2
                or type(self.tick_count) is not int or self.tick_count < 1):
            raise ValueError("invalid doubled-point OHLC or tick count")

    @property
    def close_ms(self):
        return self.open_ms + self.period * MINUTE_MS


def completed_m1(open_ms, available_ms, ticks):
    """Aggregate supplied fixtures for one half-open UTC minute.

    Completeness of the source and receipt time are caller assertions. This
    function cannot establish that all real quotes have arrived. Equal-time
    ticks retain supplied order; no missing-minute candle is fabricated.
    """
    _validate_window(open_ms, available_ms, 1)
    first = high = low = close = previous = None
    count = 0
    for tick in ticks:
        if (type(tick) is not Tick
                or not open_ms <= tick.ms < open_ms + MINUTE_MS
                or (previous is not None and tick.ms < previous)):
            raise ValueError("tick outside minute or out of order")
        mid = tick.bid + tick.ask
        if first is None:
            first = high = low = mid
        high, low = max(high, mid), min(low, mid)
        close, previous = mid, tick.ms
        count += 1
    if not count:
        raise ValueError("empty minute")
    return CompletedMid(open_ms, available_ms, 1, first, high, low, close, count)


@dataclass(frozen=True)
class Setup:
    side: int
    peak_open_ms: int
    formed_close_ms: int
    observed_ms: int
    expires_ms: int
    trigger_mid_x2: int
    invalidation_mid_x2: int

    @property
    def trading_authorized(self):
        return False


@dataclass(frozen=True)
class Observation:
    asof_ms: int
    status: str
    gap_reset: bool
    m5: CompletedMid | None
    setup: Setup | None
    spec_sha256: str = SPEC_SHA256

    @property
    def trading_authorized(self):
        return False


def _direction(bar, side):
    return ((bar.high_x2, bar.low_x2) if side == 1
            else (-bar.low_x2, -bar.high_x2))


def _prior_atr(bars):
    """Exact arithmetic mean TR over 14 bars with a preceding close."""
    return Fraction(sum(max(b.high_x2 - b.low_x2,
                            abs(b.high_x2 - p.close_x2),
                            abs(b.low_x2 - p.close_x2))
                        for p, b in zip(bars, bars[1:])), SPEC.atr_bars)


def _find(history, asof_ms, consumed_peak):
    """Detect a past peak from the completed prefix, never a future pivot."""
    # Latest peak wins. An ambiguous same-peak direction is abstention.
    for length in range(1, SPEC.max_pullback_bars + 1):
        required = SPEC.atr_bars + 1 + SPEC.impulse_bars + length
        if len(history) < required:
            continue
        window = history[-required:]
        prior = window[:SPEC.atr_bars + 1]
        impulse = window[SPEC.atr_bars + 1:-length]
        pullback = window[-length:]
        peak = impulse[-1].open_ms
        if consumed_peak is not None and peak <= consumed_peak:
            continue
        atr = _prior_atr(prior)
        if atr <= 0:
            continue
        matches = []
        for side in (1, -1):
            leg = [_direction(b, side) for b in impulse]
            retrace = [_direction(b, side) for b in pullback]
            peak_value = leg[-1][0]
            trough = min(range(len(leg)), key=lambda i: leg[i][1])
            size = peak_value - leg[trough][1]
            if (trough > len(leg) - 3
                    or any(h >= peak_value for h, _ in leg[:-1])
                    or size < SPEC.impulse_atr * atr):
                continue
            pb_high = max(h for h, _ in retrace)
            pb_low = min(l for _, l in retrace)
            depth = peak_value - pb_low
            if (pb_high >= peak_value or depth <= 0
                    or depth * SPEC.retrace_den > size * SPEC.retrace_num):
                continue
            tail = leg[-SPEC.impulse_tail_bars:]
            if (sum(h-l for h,l in retrace) * len(tail)
                    >= sum(h-l for h,l in tail) * length):
                continue
            trigger = pb_high + SPEC.entry_buffer_x2
            invalidation = pb_low - SPEC.stop_buffer_x2
            if not SPEC.min_distance_x2 <= trigger-invalidation <= SPEC.max_distance_x2:
                continue
            formed = pullback[-1].close_ms
            expiry = formed + SPEC.trigger_bars * MINUTE_MS
            if asof_ms >= expiry:
                continue
            matches.append(Setup(side, peak, formed, asof_ms, expiry,
                                 side * trigger, side * invalidation))
        if matches:
            return matches[0] if len(matches) == 1 else None
    return None


class MomentumPullback:
    """Bounded causal M1 -> completed M5 + non-executable setup lifecycle.

    Idle/warm-up -> armed -> invalidated/expired. Gap reset clears all
    feature history and the setup. No trigger or trade confirmation yet.
    """
    def __init__(self):
        self._history = deque(maxlen=SPEC.atr_bars + 1 + SPEC.impulse_bars
                              + SPEC.max_pullback_bars)
        self._m5_parts = []
        self._m5 = self._setup = self._consumed_peak = None
        self._previous = self._asof = None

    def _reset(self):
        self._history.clear()
        self._m5_parts.clear()
        self._m5 = self._setup = self._consumed_peak = None

    def _merge_m5(self, bar, asof_ms):
        if bar.open_ms % (5 * MINUTE_MS) == 0:
            self._m5_parts = [bar]
        elif self._m5_parts:
            self._m5_parts.append(bar)
        if len(self._m5_parts) == 5:
            rows = self._m5_parts
            self._m5 = CompletedMid(
                rows[0].open_ms, asof_ms, 5, rows[0].open_x2,
                max(b.high_x2 for b in rows), min(b.low_x2 for b in rows),
                rows[-1].close_x2, sum(b.tick_count for b in rows),
            )
            self._m5_parts = []

    def push(self, bar, *, asof_ms):
        _dev_time(asof_ms)
        if type(bar) is not CompletedMid or bar.period != 1:
            raise ValueError("explicit completed M1 required")
        if (bar.available_ms > asof_ms
                or (self._asof is not None and asof_ms < self._asof)
                or (self._previous is not None and
                    (bar.open_ms <= self._previous.open_ms
                     or bar.available_ms < self._previous.available_ms))):
            raise ValueError("future or nonmonotonic observation")
        gap = self._previous is not None and bar.open_ms != self._previous.close_ms
        if gap:
            self._reset()
        self._merge_m5(bar, asof_ms)
        self._history.append(bar)
        self._previous, self._asof = bar, asof_ms

        # Terminal transitions do not rearm on the same bar. A consumed
        # peak cannot be reused, even if subsequent retracement looks better.
        if self._setup is not None:
            setup = self._setup
            breached = (bar.low_x2 <= setup.invalidation_mid_x2 if setup.side == 1
                        else bar.high_x2 >= setup.invalidation_mid_x2)
            if asof_ms >= setup.expires_ms or breached:
                self._setup = None
                status = "invalidated" if breached else "expired"
            else:
                status = "armed"
        elif gap:
            status = "gap_reset"
        else:
            self._setup = _find(list(self._history), asof_ms, self._consumed_peak)
            if self._setup is not None:
                self._consumed_peak = self._setup.peak_open_ms
                status = "armed"
            elif len(self._history) < SPEC.atr_bars + 1 + SPEC.impulse_bars + 1:
                status = "warming_up"
            else:
                status = "idle"
        return Observation(asof_ms, status, gap, self._m5, self._setup)
