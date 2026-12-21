"""AT-M003 offline suitability observations; never authorization.

Own the causal setup, activity, M15 volatility and quote-quality streams so
that a caller cannot attach a future or unrelated condition snapshot. Only
explicit development-period fixtures are accepted; no historical loader.
"""
from collections import deque
from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from .market_conditions import (
    ClosedMidBar, ConditionObservation, MarketConditions, POLICY as CONDITION_POLICY,
    POLICY_SHA256 as CONDITION_SHA256, Ratio, TimedQuote,
)
from .market_sessions import SessionClock, SessionLabel
from .momentum_pullback import (
    CompletedMid, MomentumPullback, Setup, MINUTE_MS,
    START_MS, END_MS, SPEC_SHA256,
)

PROTOCOL = "pullback_market_suitability_fixture_v1"


@dataclass(frozen=True)
class ActivityPolicy:
    prior_minutes: int = 21
    min_ratio_num: int = 1
    min_ratio_den: int = 2
    max_m1_age_exclusive_ms: int = MINUTE_MS


@dataclass(frozen=True)
class Variant:
    name: str
    require_overlap: bool
    volatility_bands: tuple[str, ...]


ACTIVITY = ActivityPolicy()
# Small, immutable one-factor ablations. No variant selection or tuning.
VARIANTS = (
    Variant("london_or_ny_normal_high", False, ("normal", "high")),
    Variant("london_ny_overlap_normal_high", True, ("normal", "high")),
    Variant("london_or_ny_high_only", False, ("high",)),
)


def _policy_sha(clock):
    return sha256(json.dumps({
        "protocol": PROTOCOL,
        "activity": asdict(ACTIVITY),
        "variants": [asdict(v) for v in VARIANTS],
        "session_policy": clock.policy_sha256,
        "condition_policy": CONDITION_SHA256,
        "setup_spec": SPEC_SHA256,
    }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _session_reasons(label, variant):
    reasons = []
    for flag, reason in ((label.weekend_proxy, "weekend_proxy"),
                         (label.weekly_transition_proxy, "weekly_transition_proxy"),
                         (label.daily_rollover_proxy, "daily_rollover_proxy")):
        if flag:
            reasons.append(reason)
    london = "london" in label.clock_sessions
    ny = "new_york" in label.clock_sessions
    allowed = london and ny if variant.require_overlap else london or ny
    if not allowed:
        reasons.append("outside_candidate_session")
    return reasons


@dataclass(frozen=True)
class VariantAssessment:
    variant: str
    market_blockers: tuple[str, ...]
    setup_blockers: tuple[str, ...]

    @property
    def market_eligible(self):
        return not self.market_blockers

    @property
    def setup_eligible(self):
        return self.market_eligible and not self.setup_blockers

    @property
    def trading_authorized(self):
        return False


@dataclass(frozen=True)
class SuitabilityObservation:
    asof_ms: int
    policy_sha256: str
    session: SessionLabel
    condition: ConditionObservation
    m1_age_ms: int | None
    current_tick_count: int | None
    prior_activity_samples: int
    prior_activity_median: int | None
    activity_ratio: Ratio | None
    setup: Setup | None
    variants: tuple[VariantAssessment, ...]

    @property
    def news_checked(self):
        # News availability is intentionally separate (AT-M006).
        return False

    @property
    def trading_authorized(self):
        return False


class PullbackMarketGate:
    """One ordered fixture stream, fixed variant set, bounded memory.

    M15s are derived only after fifteen aligned contiguous M1s. A missing
    minute resets the entire context (including quote baselines and setup).
    This is conservative: no partial bucket, no gap bridging, no stale
    reference reuse, even if the quote stream itself appeared continuous.
    """
    def __init__(self):
        self._session = SessionClock()
        self._policy_sha256 = _policy_sha(self._session)
        self._setup_tracker = MomentumPullback()
        self._clock = None
        self._last_m1 = None
        self._last_setup_observation = None
        self._reset_context()

    def _reset_context(self):
        self._conditions = MarketConditions()
        self._m15_parts = []
        self._activity = deque(maxlen=ACTIVITY.prior_minutes)
        self._prior_count = 0
        self._prior_median = None

    def _check_clock(self, now):
        if (type(now) is not int or not START_MS <= now < END_MS
                or (self._clock is not None and now < self._clock)):
            raise ValueError("explicit nondecreasing development observation time required")

    def update_m1(self, bar, *, asof_ms):
        """Feed a completed minute; return its non-executable setup observation."""
        self._check_clock(asof_ms)
        if (type(bar) is not CompletedMid or bar.period != 1
                or bar.available_ms > asof_ms):
            raise ValueError("available completed M1 required")
        prior = self._last_m1
        if prior is not None and (bar.open_ms <= prior.open_ms
                                  or bar.available_ms < prior.available_ms):
            raise ValueError("reversed or duplicate M1")
        # The existing setup tracker validates the same timestamps and resets
        # its own state on a missing minute. No context is changed on rejection.
        setup = self._setup_tracker.push(bar, asof_ms=asof_ms)
        if setup.gap_reset:
            self._reset_context()

        self._prior_count = len(self._activity)
        self._prior_median = (sorted(self._activity)[ACTIVITY.prior_minutes // 2]
                              if self._prior_count == ACTIVITY.prior_minutes else None)
        self._activity.append(bar.tick_count)

        period = CONDITION_POLICY.period_ms
        if bar.open_ms % period == 0:
            self._m15_parts = [bar]
        elif self._m15_parts:
            self._m15_parts.append(bar)
        if len(self._m15_parts) == period // MINUTE_MS:
            rows = self._m15_parts
            self._conditions.update_bar(ClosedMidBar(
                rows[0].open_ms, asof_ms, rows[0].open_x2,
                max(b.high_x2 for b in rows), min(b.low_x2 for b in rows),
                rows[-1].close_x2, sum(b.tick_count for b in rows),
            ))
            self._m15_parts = []

        self._last_m1, self._clock = bar, asof_ms
        self._last_setup_observation = setup
        return setup

    def update_quote(self, quote):
        if type(quote) is not TimedQuote:
            raise ValueError("typed quote with explicit side and receipt times required")
        self._check_clock(quote.available_ms)
        self._conditions.update_quote(quote)
        self._clock = quote.available_ms

    def observe(self, now_ms):
        """Evaluate all declared variants at now, with no future data.

        A currently eligible setup is not confirmation. In particular M003
        does not attest conditions at formation or model intrabar invalidation.
        M004 must explicitly own that lifecycle and recheck at confirmation.
        """
        self._check_clock(now_ms)
        label = self._session.classify_ms(now_ms)
        condition = self._conditions.observe(now_ms)
        common = list(condition.data_issues) + list(condition.stress_flags)
        age = count = ratio = None
        if self._last_m1 is None:
            common.append("missing_m1")
        else:
            age = now_ms - self._last_m1.close_ms
            count = self._last_m1.tick_count
            if age >= ACTIVITY.max_m1_age_exclusive_ms:
                common.append("stale_m1")
        if self._prior_median is None:
            common.append("activity_reference_warmup")
        elif count is not None:
            ratio = Ratio(count, self._prior_median)
            if count * ACTIVITY.min_ratio_den < self._prior_median * ACTIVITY.min_ratio_num:
                common.append("low_tick_activity")
        # Defense in depth: unrecognized condition state cannot pass.
        if condition.status != "observations_ready" and not (
                condition.data_issues or condition.stress_flags):
            common.append("condition_unverified")

        setup = (self._last_setup_observation.setup
                 if self._last_setup_observation is not None else None)
        assessments = []
        for variant in VARIANTS:
            market = common + _session_reasons(label, variant)
            if condition.volatility_band not in variant.volatility_bands:
                market.append("volatility_band_not_allowed")
            setup_reasons = []
            if setup is None:
                setup_reasons.append("no_armed_setup")
            else:
                if now_ms >= setup.expires_ms:
                    setup_reasons.append("setup_expired")
                if _session_reasons(self._session.classify_ms(setup.observed_ms), variant):
                    setup_reasons.append("setup_observed_outside_candidate_session")
            assessments.append(VariantAssessment(variant.name, tuple(market),
                                                 tuple(setup_reasons)))
        self._clock = now_ms
        return SuitabilityObservation(
            now_ms, self._policy_sha256, label, condition, age, count,
            self._prior_count, self._prior_median, ratio, setup, tuple(assessments))
