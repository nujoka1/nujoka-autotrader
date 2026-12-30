"""AT-M005: isolated, synthetic EURUSD/USD execution case.

Own the earlier confirmation stream. One fixed candidate and at most one
simulated round trip per case. No broker, files, portfolio or order authority.
"""
from dataclasses import asdict, dataclass
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
import json

from .cost_accounting import RoundTrip, net_usd
from .market_conditions import POLICY as QUOTE_POLICY, TimedQuote
from .momentum_pullback import MINUTE_MS, SPEC, START_MS, END_MS, Setup
from .pullback_confirmation import PullbackConfirmation, CONFIRMATIONS
from .pullback_market_gate import VARIANTS
from .risk_gate import Policy, Snapshot
from .sizing import exact, decimal_exact
from .stressed_sizing import CostEnvelope, StressAssessment, assess_stressed

PROTOCOL = "pullback_isolated_execution_fixture_v1"
EXIT_MODES = ("fixed_2r_30m", "fixed_2r_30m_m5_loss")
PRICE_SCALE = 100_000
HOLD_MS = 30 * MINUTE_MS
RISK_POLICY = Policy()  # existing limits, unchanged


@dataclass(frozen=True)
class Candidate:
    market: str
    confirmation: str
    exit_mode: str

    def __post_init__(self):
        if (self.market not in tuple(v.name for v in VARIANTS)
                or self.confirmation not in CONFIRMATIONS
                or self.exit_mode not in EXIT_MODES):
            raise ValueError("unknown fixed candidate combination")


@dataclass(frozen=True)
class Timing:
    entry_latency_ms: int
    exit_latency_ms: int
    entry_expiry_ms: int

    def __post_init__(self):
        if (any(type(x) is not int or x < 0 for x in vars(self).values())
                or self.entry_latency_ms >= self.entry_expiry_ms):
            raise ValueError("invalid explicit synthetic timing")


@dataclass(frozen=True)
class AccountFixture:
    equity: D
    day_start_equity: D
    peak_equity: D
    free_margin: D
    minimum_units: D
    step_units: D
    maximum_units: D
    margin_rate: D
    available_ms: int
    reconciled: bool
    demo: bool
    halted: bool
    flat: bool

    def __post_init__(self):
        if type(self.available_ms) is not int or not START_MS <= self.available_ms < END_MS:
            raise ValueError("explicit development account availability required")


@dataclass(frozen=True)
class Position:
    setup: Setup
    entry_ms: int
    entry_points: int
    stop_points: int
    target_points: int
    units: D
    sizing: StressAssessment
    account: AccountFixture


@dataclass(frozen=True)
class ExitRequest:
    requested_ms: int
    reason: str


@dataclass(frozen=True)
class CompletedTrade:
    position: Position
    exit_ms: int
    exit_points: int
    reason: str
    gross_usd: D
    commission_usd: D
    financing_debit_usd: D
    net_usd: D

    @property
    def loss_exceeds_stress_estimate(self):
        return -exact(self.net_usd) > exact(self.position.sizing.stressed_loss_usd)


@dataclass(frozen=True)
class CaseReport:
    status: str
    reason: str
    candidate: Candidate
    policy_sha256: str
    confirmation_ms: int | None
    confirmation_policy_sha256: str | None
    sizing: StressAssessment | None
    position: Position | None
    exit_request: ExitRequest | None
    trade: CompletedTrade | None

    @property
    def trading_authorized(self):
        return False

    @property
    def research_accepted(self):
        return False

    @property
    def news_checked(self):
        return False


def _price(points):
    return decimal_exact(F(points, PRICE_SCALE))


def _canonical(value):
    return str(value) if isinstance(value, D) else value


def _stop(setup):
    # Round the diagnostic midpoint level AWAY from entry on the quote grid.
    x2 = setup.invalidation_mid_x2
    return x2 // 2 if setup.side == 1 else -(-x2 // 2)


def _mark(quote, side):
    return quote.bid_points if side == 1 else quote.ask_points


def _mid_adverse(quote, setup):
    return setup.side * (quote.bid_points+quote.ask_points-setup.invalidation_mid_x2) <= 0


class PullbackExecutionCase:
    """One fixed candidate; explicit fixture costs and timing, no defaults.

    Pending entry is terminal on any rejection. Open exposure remains visible
    until a subsequent observed executable-side quote completes the requested
    exit. No invented fill on silence, gap or end of input.
    """
    def __init__(self, candidate, costs, timing):
        if type(candidate) is not Candidate or type(costs) is not CostEnvelope or type(timing) is not Timing:
            raise ValueError("typed candidate, explicit costs and timing required")
        self._candidate, self._costs, self._timing = candidate, costs, timing
        self._engine = PullbackConfirmation()
        self._status, self._reason = "observing", "awaiting_confirmation"
        self._confirmation = self._sizing = self._position = self._exit = self._trade = None
        self._last_quote = self._m5 = None

    def report(self):
        identity = sha256(json.dumps({
            "protocol": PROTOCOL, "candidate": asdict(self._candidate),
            "costs": asdict(self._costs), "timing": asdict(self._timing),
            "risk_policy": asdict(RISK_POLICY), "target_r": 2, "max_hold_ms": HOLD_MS,
        }, default=_canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return CaseReport(self._status, self._reason, self._candidate, identity,
                          self._confirmation.asof_ms if self._confirmation else None,
                          self._confirmation.policy_sha256 if self._confirmation else None,
                          self._sizing, self._position, self._exit, self._trade)

    def _reject(self, reason):
        self._status, self._reason = "entry_rejected", reason

    def _entry_deadline(self):
        return min(self._confirmation.asof_ms+self._timing.entry_expiry_ms,
                   self._confirmation.setup.expires_ms)

    def _request(self, now, reason):
        if self._exit is None:
            self._exit = ExitRequest(now, reason)
        elif reason == "stop" and self._exit.reason != "stop":
            # Stop overrides every other reason, without delaying an earlier
            # already scheduled liquidation.
            self._exit = ExitRequest(self._exit.requested_ms, "stop")
        self._status, self._reason = "exit_pending", self._exit.reason

    def _time_exit(self, now):
        if self._position is not None and now >= self._position.entry_ms+HOLD_MS:
            self._request(now, "time")

    def _observe_lifecycle(self, event):
        """Internal entry-only extension point; base is the ungated M005 control."""
        if self._status == "observing" and event is not None and event.status == "confirmed":
            for variant in event.variants:
                if (variant.market_variant == self._candidate.market
                        and variant.confirmation_variant == self._candidate.confirmation
                        and variant.status == "confirmed"):
                    self._confirmation = event
                    self._status, self._reason = "entry_pending", "confirmed"
                    break

    def _pending_observation(self, now_ms):
        """M005 synthetic control; M006 derives a calendar-restricted case."""
        return True

    def _before_fill(self, position):
        """Entry-only extension point, after the independent sizing gate."""
        return True

    def _after_close(self, trade):
        """Called only after simulated exposure has closed."""

    def update_m1(self, bar, *, asof_ms):
        was_pending = self._status == "entry_pending"
        event = self._engine.update_m1(bar, asof_ms=asof_ms)
        observed = self._engine.last_m1_observation
        if self._status == "observing":
            self._observe_lifecycle(event)
        if self._status == "entry_pending":
            if asof_ms >= self._entry_deadline():
                self._reject("entry_expired")
            elif observed.setup != self._confirmation.setup:
                self._reject("setup_invalidated_or_reset")
            elif (self._last_quote is None
                  or asof_ms-min(self._last_quote.bid_ms,self._last_quote.ask_ms)
                  > QUOTE_POLICY.max_quote_age_ms):
                self._reject("entry_quote_discontinuity")
            elif was_pending:
                self._pending_observation(asof_ms)
        if observed.gap_reset:
            self._m5 = None
            if self._position is not None:
                self._request(asof_ms, "missing_m1_gap")
        if self._position is not None:
            new = observed.m5
            previous = self._m5
            if new is not None and (previous is None or new.open_ms > previous.open_ms):
                self._m5 = new
                if (self._candidate.exit_mode == EXIT_MODES[1] and previous is not None
                        and new.open_ms == previous.close_ms
                        and previous.open_ms >= self._position.entry_ms
                        and self._position.setup.side*(new.close_x2-previous.close_x2) <= 0):
                    self._request(asof_ms, "m5_momentum_loss")
            self._time_exit(asof_ms)
        return self.report()

    def _entry_sizing(self, snapshot):
        return assess_stressed(snapshot, RISK_POLICY, self._costs,
                               symbol="EURUSD", account_currency="USD")

    def _entry(self, quote, account, prior):
        setup = self._confirmation.setup
        side, now = setup.side, quote.available_ms
        stop = _stop(setup)
        mark = _mark(quote, side)
        if now >= self._entry_deadline():
            self._reject("entry_expired")
            return
        if (prior is None or now-prior.available_ms > QUOTE_POLICY.max_receipt_gap_ms
                or now-min(prior.bid_ms,prior.ask_ms) > QUOTE_POLICY.max_quote_age_ms
                or now-min(quote.bid_ms,quote.ask_ms) > QUOTE_POLICY.max_quote_age_ms):
            self._reject("entry_quote_discontinuity")
            return
        if _mid_adverse(quote, setup) or side*(mark-stop) <= 0:
            self._reject("entry_stop_already_breached")
            return
        if now <= self._confirmation.asof_ms or now < self._confirmation.asof_ms+self._timing.entry_latency_ms:
            return
        # A later receipt of old prices is not an execution opportunity.
        if min(quote.bid_ms,quote.ask_ms) <= self._confirmation.asof_ms:
            self._reject("entry_quote_not_after_confirmation")
            return
        gate = self._engine.observe_market(now)
        assessment = next(v for v in gate.variants if v.variant == self._candidate.market)
        if not assessment.setup_eligible or gate.setup != setup:
            self._reject("entry_market_gate")
            return
        if side*(quote.bid_points+quote.ask_points-setup.trigger_mid_x2) < 0:
            self._reject("entry_trigger_no_longer_reached")
            return
        if account is None:
            self._reject("missing_account_fixture")
            return
        entry = (quote.ask_points if side == 1 else quote.bid_points)+side*self._costs.entry_slippage_points
        risk_points = side*(entry-stop)
        if (min(entry,stop) <= 0 or risk_points <= 0
                or 2*risk_points > SPEC.max_distance_x2):
            self._reject("entry_stop_distance_invalid")
            return
        target = entry+side*2*risk_points
        if target <= 0:
            self._reject("invalid_target")
            return
        # The risk gate already adds actual spread. Use mark-to-stop here,
        # not entry-to-stop, so spread and entry slippage are counted once.
        snap = Snapshot(account.equity,account.day_start_equity,account.peak_equity,
                        account.free_margin,_price(quote.bid_points),_price(quote.ask_points),
                        account.minimum_units,account.step_units,account.maximum_units,
                        account.margin_rate,_price(side*(mark-stop)),
                        decimal_exact(self._costs.base_extra),now,min(quote.bid_ms,quote.ask_ms),
                        account.available_ms,account.reconciled,account.demo,
                        account.halted,account.flat)
        self._sizing = self._entry_sizing(snap)
        if not self._sizing.risk.allowed:
            self._reject(self._sizing.risk.reason)
            return
        position = Position(setup,now,entry,stop,target,self._sizing.risk.units,
                            self._sizing,account)
        if not self._before_fill(position):
            return
        self._position = position
        self._m5 = None
        self._status, self._reason = "open", "hypothetical_fill"

    def _close(self, quote):
        p = self._position
        side = p.setup.side
        fill = _mark(quote,side)-side*self._costs.exit_slippage_points
        if fill <= 0:
            raise ValueError("invalid synthetic liquidation price")
        units = exact(p.units)
        commission = decimal_exact(units*F(self._costs.commission_points,PRICE_SCALE)
                                   +exact(self._costs.fixed_commission_usd))
        financing = decimal_exact(units*F(self._costs.financing_debit_points,PRICE_SCALE)
                                  +exact(self._costs.fixed_financing_usd))
        gross = decimal_exact(units*F(side*(fill-p.entry_points),PRICE_SCALE))
        net = net_usd(RoundTrip(p.units,_price(p.entry_points),_price(fill),
                                commission,decimal_exact(-exact(financing)),side))
        self._trade = CompletedTrade(p,quote.available_ms,fill,self._exit.reason,
                                     gross,commission,financing,net)
        self._status, self._reason = "closed", self._exit.reason
        self._position = self._exit = None
        self._after_close(self._trade)

    def update_quote(self, quote, *, account=None):
        if type(quote) is not TimedQuote:
            raise ValueError("typed quote required")
        if account is not None and (type(account) is not AccountFixture
                                    or account.available_ms > quote.available_ms):
            raise ValueError("account fixture must already be available")
        event = self._engine.update_quote(quote)
        prior, self._last_quote = self._last_quote, quote
        if self._status == "observing":
            self._observe_lifecycle(event)
        if self._status == "entry_pending":
            if quote.available_ms >= self._entry_deadline():
                self._reject("entry_expired")
            elif self._pending_observation(quote.available_ms):
                self._entry(quote,account,prior)
        elif self._position is not None:
            p, now = self._position, quote.available_ms
            side = p.setup.side
            mark = _mark(quote,side)
            side_ms = quote.bid_ms if side == 1 else quote.ask_ms
            fresh_side = now-side_ms <= RISK_POLICY.max_age_ms
            if side*(mark-p.stop_points) <= 0:
                self._request(now,"stop")
            elif (prior is None or now-prior.available_ms > QUOTE_POLICY.max_receipt_gap_ms
                  or now-min(prior.bid_ms,prior.ask_ms) > QUOTE_POLICY.max_quote_age_ms
                  or not fresh_side):
                self._request(now,"quote_discontinuity")
            elif side*(mark-p.target_points) >= 0:
                self._request(now,"target")
            self._time_exit(now)
            if (self._exit is not None and fresh_side
                    and now > self._exit.requested_ms
                    and now >= self._exit.requested_ms+self._timing.exit_latency_ms
                    and side_ms > self._exit.requested_ms):
                self._close(quote)
        return self.report()

    def advance(self, now_ms):
        event = self._engine.advance(now_ms)
        if self._status == "observing":
            self._observe_lifecycle(event)
        if self._status == "entry_pending":
            if now_ms >= self._entry_deadline():
                self._reject("entry_expired")
            elif (self._last_quote is None
                  or now_ms-min(self._last_quote.bid_ms,self._last_quote.ask_ms)
                  > QUOTE_POLICY.max_quote_age_ms):
                self._reject("entry_quote_discontinuity")
            else:
                self._pending_observation(now_ms)
        if self._position is not None:
            self._time_exit(now_ms)
            if (self._last_quote is None
                    or now_ms-min(self._last_quote.bid_ms,self._last_quote.ask_ms)
                    > QUOTE_POLICY.max_quote_age_ms):
                self._request(now_ms,"quote_discontinuity")
        return self.report()
