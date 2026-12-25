"""AT-M004: causal offline continuation evidence, never executable intents.

The entire lifecycle owns its M003 gate. A setup rejected at formation cannot
be rescued by a later favourable snapshot. Only a subsequent fully observed
M1 close may confirm; midpoint diagnostics are not bid/ask fills.
"""
from dataclasses import dataclass
from hashlib import sha256
import json

from .market_conditions import POLICY as QUOTE_POLICY
from .momentum_pullback import CompletedMid, Setup
from .pullback_market_gate import PullbackMarketGate, SuitabilityObservation

PROTOCOL = "pullback_continuation_fixture_v1"
CONFIRMATIONS = ("close_break", "close_break_activity_range")


@dataclass(frozen=True)
class VariantDecision:
    market_variant: str
    confirmation_variant: str
    status: str
    blockers: tuple[str, ...]

    @property
    def trading_authorized(self):
        return False


@dataclass(frozen=True)
class LifecycleEvent:
    asof_ms: int
    status: str
    reason: str
    setup: Setup
    formation_bar: CompletedMid
    formation_gate: SuitabilityObservation
    decision_gate: SuitabilityObservation
    decision_bar: CompletedMid | None
    variants: tuple[VariantDecision, ...]
    policy_sha256: str

    @property
    def trading_authorized(self):
        return False

    @property
    def news_checked(self):
        return False


@dataclass(frozen=True)
class _Armed:
    setup: Setup
    bar: CompletedMid
    gate: SuitabilityObservation
    variants: tuple[VariantDecision, ...]
    policy_sha256: str


def _identity(gate):
    return sha256(json.dumps({
        "protocol": PROTOCOL,
        "market_policy": gate.policy_sha256,
        "confirmation_modes": CONFIRMATIONS,
        "formation_mid_strictly_inside_levels": True,
        "confirmation_minute_after_formation_availability": True,
        "confirmation_requires_both_quote_sides_at_or_after_close": True,
        "expiry_exclusive": True,
        "first_break_terminal": True,
        "proxy_strictly_exceeds_formation_count_and_range": True,
        "cancel_on_quote_discontinuity": True,
    }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _mid(quote):
    return quote.bid_points + quote.ask_points


def _adverse(setup, value):
    return setup.side * (value - setup.invalidation_mid_x2) <= 0


def _break(setup, value):
    return setup.side * (value - setup.trigger_mid_x2) >= 0


def _bar_adverse(setup, bar):
    return _adverse(setup, bar.low_x2 if setup.side == 1 else bar.high_x2)


def _market_blockers(assessment):
    return assessment.market_blockers + assessment.setup_blockers


def _quote_unavailable(current):
    return any(issue in current.condition.data_issues for issue in (
        "stale_quote_side", "stale_quote_receipt", "missing_quote",
    ))


class PullbackConfirmation:
    """Fixed 3 market x 2 confirmation variants, one setup lifecycle.

    Input methods are ordered by availability. On a close boundary, feed an
    already available quote before the bar if it is to count at that time.
    Rejected formations and first-break outcomes are terminal for that setup.
    Only explicit clock advances can expire a silent stream; this is not an
    independent live supervisor.
    """
    def __init__(self):
        self._gate = PullbackMarketGate()
        self._armed = None
        self._seen = None
        self._last_quote = None
        self._last_m1_observation = None

    @property
    def last_m1_observation(self):
        """Immutable completed-feature evidence from the last accepted M1."""
        return self._last_m1_observation

    def observe_market(self, now_ms):
        """Diagnostic only; call advance() to process lifecycle clock events."""
        return self._gate.observe(now_ms)

    def _event(self, armed, current, status, reason, variants, bar=None):
        return LifecycleEvent(current.asof_ms, status, reason, armed.setup,
                              armed.bar, armed.gate, current, bar, variants,
                              armed.policy_sha256)

    def _finish(self, current, reason, bar=None, *, status="cancelled"):
        armed = self._armed
        decisions = tuple(
            VariantDecision(v.market_variant, v.confirmation_variant, status, (reason,))
            if v.status == "armed" else v for v in armed.variants
        )
        self._armed = None
        return self._event(armed, current, status, reason, decisions, bar)

    def _form(self, bar, current):
        setup = current.setup
        self._seen = setup
        quote = current.condition.quote
        common = []
        if quote is None:
            common.append("formation_quote_missing")
        elif _adverse(setup, _mid(quote)):
            common.append("formation_quote_invalidated")
        elif _break(setup, _mid(quote)):
            common.append("formation_quote_already_broken")
        decisions = []
        for market in current.variants:
            blockers = _market_blockers(market) + tuple(common)
            for mode in CONFIRMATIONS:
                decisions.append(VariantDecision(
                    market.variant, mode, "formation_blocked" if blockers else "armed", blockers))
        armed = _Armed(setup, bar, current, tuple(decisions), _identity(current))
        if any(v.status == "armed" for v in decisions):
            self._armed = armed
            status, reason = "armed", "formation_gate_passed"
        else:
            status, reason = "formation_rejected", "formation_gate_blocked"
        return self._event(armed, current, status, reason, armed.variants, bar)

    def _confirm(self, bar, current):
        armed = self._armed
        setup = armed.setup
        quote = current.condition.quote
        common = []
        # Even a delayed observation of a close that occurred before setup
        # availability cannot be used. Reject the first break; do not fish
        # for a better later bar after a blocked confirmation.
        if bar.open_ms < setup.observed_ms or current.asof_ms <= setup.observed_ms:
            common.append("confirmation_minute_not_after_formation")
        if quote is None:
            common.append("confirmation_quote_missing")
        else:
            if min(quote.bid_ms, quote.ask_ms) < bar.close_ms:
                common.append("confirmation_quote_precedes_close")
            if not _break(setup, _mid(quote)):
                common.append("confirmation_quote_not_beyond_trigger")
        market_by_name = {v.variant: v for v in current.variants}
        decisions = []
        for v in armed.variants:
            if v.status != "armed":
                decisions.append(v)
                continue
            blockers = list(_market_blockers(market_by_name[v.market_variant])) + common
            if v.confirmation_variant == "close_break_activity_range":
                if bar.tick_count <= armed.bar.tick_count:
                    blockers.append("confirmation_activity_not_expanded")
                if bar.high_x2-bar.low_x2 <= armed.bar.high_x2-armed.bar.low_x2:
                    blockers.append("confirmation_range_not_expanded")
            decisions.append(VariantDecision(
                v.market_variant, v.confirmation_variant,
                "confirmation_blocked" if blockers else "confirmed", tuple(blockers)))
        self._armed = None
        status = ("confirmed" if any(v.status == "confirmed" for v in decisions)
                  else "confirmation_rejected")
        return self._event(armed, current, status, "first_completed_close_break",
                           tuple(decisions), bar)

    def update_m1(self, bar, *, asof_ms):
        """Return a lifecycle transition or None; no signal from the formation bar."""
        observation = self._gate.update_m1(bar, asof_ms=asof_ms)
        self._last_m1_observation = observation
        if observation.gap_reset:
            self._last_quote = None
        if self._armed is not None:
            current = self._gate.observe(asof_ms)
            setup = self._armed.setup
            if observation.gap_reset:
                return self._finish(current, "missing_m1_gap", bar)
            if _bar_adverse(setup, bar):
                # Includes a bar crossing both levels; never assume favourable
                # intrabar ordering based on OHLC.
                return self._finish(current, "bar_invalidation", bar)
            if asof_ms >= setup.expires_ms:
                return self._finish(current, "setup_expired", bar, status="expired")
            if _quote_unavailable(current):
                return self._finish(current, "quote_discontinuity", bar)
            if current.setup != setup:
                return self._finish(current, "setup_no_longer_armed", bar)
            if _break(setup, bar.close_x2):
                return self._confirm(bar, current)
            return None
        if observation.setup is not None and observation.setup != self._seen:
            return self._form(bar, self._gate.observe(asof_ms))
        return None

    def update_quote(self, quote):
        """Observe quote invalidation/continuity, never confirm from a tick."""
        self._gate.update_quote(quote)
        prior = self._last_quote
        self._last_quote = quote
        if self._armed is None:
            return None
        setup = self._armed.setup
        now = quote.available_ms
        reason = None
        if now >= setup.expires_ms:
            return self._finish(self._gate.observe(now), "setup_expired", status="expired")
        if _adverse(setup, _mid(quote)):
            reason = "quote_invalidation"
        elif (prior is None or now-prior.available_ms > QUOTE_POLICY.max_receipt_gap_ms
              or now-min(prior.bid_ms, prior.ask_ms) > QUOTE_POLICY.max_quote_age_ms
              or now-min(quote.bid_ms, quote.ask_ms) > QUOTE_POLICY.max_quote_age_ms):
            reason = "quote_discontinuity"
        if reason is not None:
            return self._finish(self._gate.observe(now), reason)
        return None

    def advance(self, now_ms):
        """Explicit as-of clock observation for expiry or silence, not a timer."""
        current = self._gate.observe(now_ms)
        if self._armed is None:
            return None
        if now_ms >= self._armed.setup.expires_ms:
            return self._finish(current, "setup_expired", status="expired")
        if _quote_unavailable(current):
            return self._finish(current, "quote_discontinuity")
        return None
