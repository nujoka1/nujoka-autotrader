"""One isolated generated EURUSD round trip. No order or rearm interface."""
from contextlib import contextmanager
from dataclasses import asdict, replace
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path

from . import fxpro_continuous as continuous
from . import fxpro_virtual as virtual
from . import fxpro_exit_stress as stress
from . import paper_release_policy as release
from . import pullback_warehouse as warehouse
from . import pullback_series, pullback_scan
from .market_conditions import TimedQuote
from .momentum_pullback import CompletedMid
from .pullback_denial import _directory, _read, _write
from .pullback_execution import _mark, _price
from .pullback_loss import LossGatedPullbackExecutionCase
from .pullback_research import _account, _source_hashes, _trade_values
from .pullback_research_protocol import PRIMARY, specification
from .pullback_research_tapes import generate
from .pullback_runtime import _binding, _indices, _journal_context, _root
from .risk_gate import Policy, Snapshot
from .sizing import decimal_exact
from .supervisor_channel import SupervisorChannel
from .supervisor_health import Heartbeat
from .supervisor_interlock import halt_status, persist_halt
from .supervisor_recovery import RecoveryAssessment
from .supervisor_runtime import publish, read_clock

FLAGS = dict(synthetic_only=True, trading_authorized=False, paper_authorized=False,
             retry_authorized=False, order_state="no_order_created")


def _implementation():
    hashes = _source_hashes()
    for name in ("paper_fixture", "fxpro_virtual", "fxpro_continuous", "fxpro_exit_stress",
                 "pullback_warehouse", "pullback_series", "pullback_scan", "research_replay", "warehouse", "candle_store", "price_units",
                 "paper_release_policy", "pullback_denial",
                 "pullback_runtime", "supervisor_channel", "supervisor_health",
                 "supervisor_runtime", "supervisor_process", "supervisor_interlock",
                 "supervisor_recovery", "risk_receipt", "signed_trial_review"):
        path = Path(__file__).with_name(name + ".py")
        hashes[path.name] = sha256(path.read_bytes()).hexdigest()
    return release.identity(hashes)


def _scope(root, fd, scene, scenario, equity, journal, account_ref, warehouse_fixture):
    if type(equity) is not int or equity not in (100, continuous.INITIAL, 10000):
        raise ValueError("unsupported generated equity")
    sc, cfg = _indices(scene, scenario)
    if type(warehouse_fixture) is not bool:
        raise ValueError("explicit generated replay mode required")
    if equity == continuous.INITIAL:
        if (type(account_ref) is not continuous.CapitalRef
                or account_ref.warehouse_fixture is not warehouse_fixture):
            raise ValueError("wrong continuous replay source")
    elif warehouse_fixture and account_ref is not None:
        raise ValueError("warehouse replay requires isolated or dedicated continuous fixture")
    if equity == continuous.INITIAL and account_ref.scan is not None:
        tape = pullback_scan.replay(account_ref.scan, scenario)
    elif equity == continuous.INITIAL and account_ref.series:
        tape = pullback_series.replay(scene, scenario)
    else:
        tape = warehouse.generate_replay(scene, scenario) if warehouse_fixture else generate(sc, cfg)
    context = _journal_context(journal)
    loss = journal.snapshot()
    capital = continuous.inspect(account_ref, scene, scenario, context) if equity == continuous.INITIAL else {}
    cursor = capital.get("cursor", 0)
    if cursor >= len(tape.events) or capital.get("scan_tape") not in (None, tape.sha256):
        raise ValueError("intraday tape exhausted or changed")
    if (loss.mode != "two_loss_latch" or loss.last_ms > tape.events[cursor].available_ms
            or loss.restart_hold or loss.checkpoint.sequence != 1 + 2 * loss.closed_count):
        raise ValueError("invalid fixture loss history")
    if not capital and (loss.closed_count or loss.entry_blocker):
        raise ValueError("fresh two-loss fixture journal required")
    candidate = LossGatedPullbackExecutionCase(
        PRIMARY, cfg.costs, cfg.timing, tape.timeline, journal=journal,
        case_id="fixture-preview").report().policy_sha256
    scope = dict(protocol="generated_round_trip_v1", binding=_binding(root, fd),
                 scene=scene, scenario=scenario, equity=equity, **context,
                 specification_sha256=release.identity(specification()),
                 candidate_sha256=candidate, tape_sha256=tape.sha256,
                 implementation_sha256=_implementation())
    if equity == continuous.INITIAL:
        scope["capital"] = capital
        scope["exit_stress"] = asdict(stress.allowance(cfg.costs, cfg.timing))
    elif account_ref is not None:
        if equity != 100:
            raise ValueError("virtual account requires USD 100")
        scope["virtual"] = virtual.inspect(account_ref, scene, scenario)
    if warehouse_fixture:
        scope["protocol"] = warehouse.PROTOCOL
        scope["warehouse"] = tape.evidence
    return scope, tape, cfg


def _fields(scope):
    digest = release.identity(scope)
    return dict(case_id="fixture-" + digest, runtime_sha256=digest,
                candidate_sha256=scope["candidate_sha256"], tape_sha256=scope["tape_sha256"],
                implementation_sha256=scope["implementation_sha256"])


def provision(root, *, journal, scene, scenario, equity, trust_sha256, account_ref=None,
              warehouse_fixture=False):
    """Return the exact plan for two fixture signers. Keep its digest separately."""
    release._hex(trust_sha256)
    root = _root(root)
    with _directory(root) as fd:
        if os.listdir(fd):
            raise ValueError("fresh private directory required")
        scope, _, _ = _scope(root, fd, scene, scenario, equity, journal, account_ref,
                             warehouse_fixture)
        now = read_clock()
        plan = dict(protocol=release.PROTOCOL, mode="synthetic_paper_only",
                    **_fields(scope), policy_sha256=release.identity(asdict(Policy())),
                    loss_sha256=release.identity(scope["loss_snapshot"]),
                    trust_sha256=trust_sha256, boot=now.boot, issued_ms=now.utc_ms,
                    expires_ms=now.utc_ms + release.MAX_PLAN_MS)
        _write(fd, "plan.json", dict(plan=plan, scope=scope))
        return plan


def _validate(envelope, trust, trust_pin, plan, pin):
    release._hex(pin)
    data = release._plain(envelope)
    release._keys(data, {"plan", "signatures"})
    release._keys(plan, release.KEYS)
    if (release.identity(plan) != pin or release.identity(data["plan"]) != pin
            or plan["trust_sha256"] != trust_pin):
        raise ValueError("wrong fixture plan or trust")
    keys = release._trust(trust, trust_pin)["keys"]
    release._keys(data["signatures"], keys)
    for role, key in keys.items():
        release._verify_signature(key["public_der_hex"], data["signatures"][role],
                                  release.signing_bytes(plan))


def _risk(position, quote, costs, observed):
    # Preserve each generated age when mapping to the host review clock.
    a = position.account
    side = position.setup.side
    offset = observed.utc_ms - quote.available_ms
    return Snapshot(a.equity, a.day_start_equity, a.peak_equity, a.free_margin,
                    _price(quote.bid_points), _price(quote.ask_points),
                    a.minimum_units, a.step_units, a.maximum_units, a.margin_rate,
                    _price(side * (_mark(quote, side) - position.stop_points)),
                    decimal_exact(costs.base_extra), observed.utc_ms,
                    min(quote.bid_ms, quote.ask_ms) + offset, a.available_ms + offset,
                    a.reconciled, a.demo, True, a.flat)


class _GeneratedCase(LossGatedPullbackExecutionCase):
    review_status = "not_reached"
    challenged = False
    evidence = None

    def _reserve(self, position):
        return super()._before_fill(position)

    def _exit_budget(self, position, snapshot, *, final):
        # Only the continuous profile has this additional veto.
        return True

    def _before_fill(self, position):
        if self.challenged:
            raise ValueError("second entry attempt")
        self.challenged = True
        self.verify()
        report = self.report()
        loss = self._journal.snapshot()
        # This isolated simulator has no external orders or other position store.
        # verify() binds the flat journal to its signed opening checkpoint.
        if (loss.checkpoint.sequence != 1 + 2 * loss.closed_count or loss.entry_blocker
                or report.position is not None or report.trade is not None
                or report.exit_request is not None or report.status != "entry_pending"
                or report.latest_pending_news.asof_ms != position.entry_ms
                or not report.latest_pending_news.clear):
            raise ValueError("ambiguous fixture exposure or news")
        recovery = RecoveryAssessment("synthetic_gross_flat_consistent_halted", False)
        observed = read_clock()
        snapshot = _risk(position, self.quote, self._costs, observed)
        if not self._exit_budget(position, replace(snapshot, halted=False), final=False):
            return False
        publish(self.monitor / "worker.json", asdict(Heartbeat(
            observed, 1, observed.monotonic_ms, snapshot.quote_ms)))
        with SupervisorChannel.launch(self.monitor) as channel:
            probe = channel.check()
            self.verify()
            result = release.review(
                **self.inputs, observed=observed, now=read_clock(), probe=probe,
                recovery=recovery, snapshot=snapshot, policy=Policy(), loss=loss,
                news=report.latest_pending_news.observation,
                persistent_halt=halt_status(self.monitor) == "persistent_halt",
                prior_attempt=False)  # won the exclusive attempt directory
            self.evidence = dict(probe=asdict(probe), observed=asdict(observed),
                                 snapshot_sha256=release.identity(asdict(snapshot)),
                                 news_sha256=release.identity(asdict(report.latest_pending_news)),
                                 recovery=asdict(recovery))
            self.review_status = result.status
            if result.status != "fixture_review_eligible_halted":
                self._reject("rejected_by_supervisor" if not probe.healthy else "review_blocked")
                return False
            self.verify()
            now = read_clock()
            age = now.monotonic_ms - observed.monotonic_ms
            elapsed = now.utc_ms - observed.utc_ms
            current = replace(snapshot, halted=False, now_ms=now.utc_ms)
            sizing = self._entry_sizing(current)
            if (now.boot != observed.boot or now.utc_ms >= self.expires_ms
                    or not 0 <= age <= 2000 or not 0 <= elapsed <= 2000
                    or abs(age - elapsed) > 1000 or sizing != position.sizing
                    or not sizing.risk.allowed or sizing.risk.units != position.units
                    or halt_status(self.monitor) != "persistent_halt"):
                self._reject("final_fixture_check_failed")
                return False
            if not self._exit_budget(position, current, final=True):
                return False
            return self._reserve(position)


class _ContinuousCase(_GeneratedCase):
    exit_review = None
    final_review = None
    first_stop = None
    stop_evidence = None

    def _entry_sizing(self, snapshot):
        sizing = stress.unified(snapshot, Policy(), self._costs, self._timing, self.limits)
        reason = sizing.risk.reason
        if self.exit_review is None and reason.startswith("exit_stress_"):
            self.exit_review = stress.Review(False, reason.removeprefix("exit_stress_"), None)
        return sizing

    def _exit_budget(self, position, snapshot, *, final):
        review = stress.check(snapshot, position, self._costs, self._timing, self.limits)
        if final:
            self.final_review = review
        if final and review != self.exit_review:
            self._reject("exit_stress_changed")
            return False
        self.exit_review = review
        if not review.allowed:
            self._reject("exit_stress_" + review.reason)
            return False
        return True

    def _request(self, now, reason):
        if reason == "stop" and self.first_stop is None:
            self.first_stop = (now, _mark(self.quote, self._position.setup.side))
        super()._request(now, reason)

    @contextmanager
    def _settling(self, position):
        # Keep the original stress envelope for sizing, review and policy hashes.
        original = self._costs
        self._costs = continuous.settlement(position, original)
        try:
            yield
        finally:
            self._costs = original

    def _reserve(self, position):
        with self._settling(position):
            return super()._reserve(position)

    def _close(self, quote):
        position = self._position
        with self._settling(position):
            super()._close(quote)
        # Attribution must never delay or veto a protective close.
        if self._trade.reason == "stop":
            when, first = self.first_stop
            side = position.setup.side
            self.stop_evidence = stress.observed_stop(
                side, position.stop_points, first, _mark(quote, side), self._trade.exit_points,
                quote.available_ms - when, self._costs.exit_slippage_points)


class _VirtualCase(_GeneratedCase):
    minimum = None

    def _entry(self, quote, account, prior):
        super()._entry(quote, account, prior)
        if self._sizing is not None:
            self.minimum = virtual.minimum_check(quote, self._confirmation.setup, self._costs)

    def _before_fill(self, position):
        # A change making the minimum affordable requires settlement support.
        raise ValueError("unexpected positive sizing on restricted USD 100 profile")


def run(root, *, journal, envelope, expected_plan_sha256, trust, expected_trust_sha256,
        account_ref=None):
    """Consume one signed fixture. Any exception after mkdir leaves it spent."""
    root = _root(root)
    with _directory(root) as fd:
        if os.listdir(fd) != ["plan.json"]:
            raise ValueError("spent or ambiguous fixture")
        saved = _read(fd, "plan.json")
        plan, original = saved["plan"], saved["scope"]
        _validate(envelope, trust, expected_trust_sha256, plan, expected_plan_sha256)
        scope, tape, cfg = _scope(root, fd, original["scene"], original["scenario"],
                                  original["equity"], journal, account_ref,
                                  original["protocol"] == warehouse.PROTOCOL)
        if (scope != original or any(plan[k] != v for k, v in _fields(scope).items())
                or plan["loss_sha256"] != release.identity(scope["loss_snapshot"])):
            raise ValueError("fixture scope changed")
        now = read_clock()
        if (plan["boot"] != now.boot or plan["mode"] != "synthetic_paper_only"
                or plan["protocol"] != release.PROTOCOL
                or not plan["issued_ms"] <= now.utc_ms < plan["expires_ms"]
                or plan["expires_ms"] - plan["issued_ms"] != release.MAX_PLAN_MS):
            raise ValueError("invalid or expired fixture window")
        ledger = continuous if "capital" in scope else virtual
        if account_ref is not None:
            ledger.claim(account_ref, scope, expected_plan_sha256)
        os.mkdir("attempt", 0o700, dir_fd=fd)
        os.fsync(fd)
        with _directory("attempt", parent=fd) as attempt:
            begin = dict(plan_sha256=expected_plan_sha256, **FLAGS)
            _write(attempt, "begin.json", begin)
            monitor = root / "attempt" / "monitor"
            os.mkdir("monitor", 0o700, dir_fd=attempt)
            os.fsync(attempt)
            persist_halt(monitor, "generated_fixture_only")
            bindings = [_binding(root, fd), _binding(monitor.parent, attempt)]
            with _directory(monitor) as m:
                bindings.append(_binding(monitor, m))

            def verify(*, terminal=False):
                if "capital" in scope:
                    continuous.check_pending(account_ref, scope, expected_plan_sha256)
                for binding in bindings:
                    path = Path(binding["path"])
                    with _directory(_root(path)) as current:
                        if _binding(path, current) != binding:
                            raise ValueError("fixture directory changed")
                if (set(os.listdir(fd)) != {"plan.json", "attempt"}
                        or set(os.listdir(attempt)) != {"begin.json", "monitor"}
                        or _read(fd, "plan.json") != saved or _read(attempt, "begin.json") != begin
                        or journal.storage_identity() != scope["loss_storage"]
                        or (not terminal and asdict(journal.snapshot()) != scope["loss_snapshot"])
                        or _implementation() != scope["implementation_sha256"]
                        or halt_status(monitor) != "persistent_halt"):
                    raise ValueError("changed fixture evidence")

            verify()
            engine = _GeneratedCase
            if account_ref is not None:
                engine = _ContinuousCase if "capital" in scope else _VirtualCase
            case = engine(PRIMARY, cfg.costs, cfg.timing, tape.timeline,
                          journal=journal, case_id=plan["case_id"])
            if "capital" in scope:
                case.limits = stress.Allowance(**scope["exit_stress"])
            case.verify, case.monitor, case.expires_ms = verify, monitor, plan["expires_ms"]
            case.inputs = dict(envelope=envelope, expected_plan_sha256=expected_plan_sha256,
                               trust=trust, expected_trust_sha256=expected_trust_sha256,
                               **_fields(scope))
            equity = Decimal(scope["equity"])
            capital = scope.get("capital", {})
            cursor = capital.get("cursor", 0)
            gap = None
            if "cursor" in capital:
                pullback_scan.restore_detector(case, tape.events, cursor)
            for end, event in enumerate(tape.events[cursor:], cursor + 1):
                if type(event) is CompletedMid:
                    report = case.update_m1(event, asof_ms=event.available_ms)
                elif type(event) is TimedQuote:
                    if "cursor" in capital and gap is None:
                        gap = pullback_scan.check_silence(case, event)
                    case.quote = event
                    if "capital" in scope:
                        account = continuous.account(event.available_ms, scope["capital"])
                    elif account_ref is not None:
                        account = virtual.account(event.available_ms, scope["virtual"])
                    else:
                        account = replace(_account(event.available_ms), equity=equity,
                                          peak_equity=equity, day_start_equity=equity,
                                          free_margin=equity)
                    report = case.update_quote(event, account=account)
                else:
                    raise ValueError("unknown fixture event")
                if report.status in ("entry_rejected", "closed"):
                    break
            verify(terminal=True)
            loss = journal.snapshot()
            closed = report.status == "closed"
            opening = scope["loss_snapshot"]
            if (report.status not in ("closed", "entry_rejected") or report.position is not None
                    or report.loss_journal_fault or loss.active_case_id is not None
                    or loss != report.loss_snapshot or loss.closed_count != opening["closed_count"] + int(closed)
                    or loss.checkpoint.sequence != opening["checkpoint"]["sequence"] + 2 * int(closed)
                    or (not closed and asdict(loss) != opening)
                    or closed != (report.trade is not None)
                    or (closed and case.review_status != "fixture_review_eligible_halted")):
                raise ValueError("unresolved generated case")
            receipt = dict(**begin, status=report.status, reason=report.reason,
                           review=case.review_status, evidence=case.evidence,
                           equity_usd=scope["equity"], checkpoint=asdict(loss.checkpoint),
                           trade=_trade_values(report.trade) if closed else None)
            if "warehouse" in scope:
                receipt["warehouse"] = scope["warehouse"]
                receipt["strategy"] = "eurusd_momentum_pullback_primary"
                receipt["tape_sha256"] = scope["tape_sha256"]
            if "capital" in scope:
                receipt["equity_usd"] = scope["capital"]["balance_usd"]
                receipt["exit_stress"] = dict(
                    limits=scope["exit_stress"],
                    entry=asdict(case.exit_review) if case.exit_review else None,
                    final=asdict(case.final_review) if case.final_review else None,
                    **stress.outcome(case.limits, case.final_review, report.trade, case.stop_evidence))
                if "cursor" in capital:
                    receipt["scan"] = dict(start=cursor, end=end, gap=gap,
                                           day_start_usd=capital["day_start_usd"])
                    if gap:
                        receipt["exit_stress"]["review_required"] = True
                continuous.bind(account_ref, scope, receipt, loss)
            elif account_ref is not None:
                receipt["minimum"] = case.minimum
                receipt["virtual_previous"] = account_ref.checkpoint
                receipt["virtual_checkpoint"] = virtual.next_checkpoint(account_ref, scope, receipt)
            _write(attempt, "terminal.json", receipt)
            _read(attempt, "terminal.json", expected=receipt)
            if account_ref is not None:
                ledger.finish(account_ref, scope, receipt)
                ledger.verify_final(account_ref, scope, receipt)
            return receipt


def recover(root, *, expected_plan_sha256, expected_receipt_sha256, account_ref=None):
    """Read-only acknowledgment against retained pins. Never retry or promote."""
    try:
        release._hex(expected_plan_sha256)
        release._hex(expected_receipt_sha256)
        root = _root(root)
        with _directory(root) as fd, _directory("attempt", parent=fd) as attempt:
            saved = _read(fd, "plan.json")
            receipt = _read(attempt, "terminal.json")
            begin = dict(plan_sha256=expected_plan_sha256, **FLAGS)
            with _directory("monitor", parent=attempt):
                if halt_status(root / "attempt" / "monitor") != "persistent_halt":
                    raise ValueError("missing fixture halt")
            if (set(os.listdir(fd)) == {"plan.json", "attempt"}
                    and set(os.listdir(attempt)) == {"begin.json", "monitor", "terminal.json"}
                    and saved["scope"]["binding"] == _binding(root, fd)
                    and release.identity(saved["scope"]) == saved["plan"]["runtime_sha256"]
                    and release.identity(saved["plan"]) == expected_plan_sha256
                    and _read(attempt, "begin.json") == begin
                    and release.identity(receipt) == expected_receipt_sha256
                    and all(receipt[k] == v for k, v in begin.items())):
                if "capital" in saved["scope"]:
                    if type(account_ref) is not continuous.CapitalRef:
                        raise ValueError("missing continuous account binding")
                    continuous.verify_final(account_ref, saved["scope"], receipt)
                elif "virtual" in saved["scope"]:
                    if type(account_ref) is not virtual.AccountRef:
                        raise ValueError("missing account binding")
                    virtual.verify_final(account_ref, saved["scope"], receipt)
                elif account_ref is not None:
                    raise ValueError("unexpected account binding")
                return dict(status="acknowledged", **FLAGS)
    except (OSError, TypeError, ValueError, KeyError, RecursionError):
        pass
    return dict(status="blocked_review", **FLAGS)


def run_series(roots, *, journal, account_ref, scenario, trust, expected_trust_sha256,
               review_plan, retain_receipt):
    """One generated series, with an external signed envelope for each opportunity.

    Both callbacks are test-harness boundaries. No key generation, automatic
    signature, retry, journal reset or account creation occurs in this runner.
    """
    if (type(account_ref) is not continuous.CapitalRef or account_ref.series is not True
            or account_ref.warehouse_fixture is not True or type(roots) is not tuple
            or len(roots) != len(pullback_series.SCHEDULE)
            or not callable(review_plan) or not callable(retain_receipt)):
        raise ValueError("dedicated series account and review callbacks required")
    _indices(0, scenario)
    release._trust(trust, expected_trust_sha256)
    roots = tuple(_root(root) for root in roots)
    if len(set(roots)) != len(roots):
        raise ValueError("distinct runtime directories required")
    for root in roots:
        with _directory(root) as fd:
            if os.listdir(fd):
                raise ValueError("fresh series runtimes required")
    ref = account_ref
    results = []
    for index, root in enumerate(roots):
        plan = provision(root, journal=journal, scene=index, scenario=scenario,
                         equity=continuous.INITIAL, trust_sha256=expected_trust_sha256,
                         account_ref=ref, warehouse_fixture=True)
        pin = release.identity(plan)
        receipt = run(root, journal=journal, envelope=review_plan(dict(plan)),
                      expected_plan_sha256=pin, trust=trust,
                      expected_trust_sha256=expected_trust_sha256, account_ref=ref)
        digest = release.identity(receipt)
        if retain_receipt(index, pin, digest, receipt["capital_checkpoint"]) is not True:
            raise ValueError("unacknowledged series checkpoint")
        ack = recover(root, expected_plan_sha256=pin, expected_receipt_sha256=digest,
                      account_ref=ref)
        if ack["status"] != "acknowledged":
            raise ValueError("series recovery evidence changed")
        results.append(receipt)
        if receipt["exit_stress"]["review_required"]:
            break
        ref = replace(ref, checkpoint=receipt["capital_checkpoint"])
    return dict(**FLAGS, receipts=tuple(results), research_accepted=False,
                review_required=results[-1]["exit_stress"]["review_required"])
