"""Pinned, generated-only USD 2500 accounts. No external balances or orders."""
from dataclasses import asdict, dataclass, replace
from decimal import Decimal as D
from fractions import Fraction as F
import os
import re
from pathlib import Path

from . import fxpro_exit_stress as stress
from . import fxpro_virtual as fx
from . import pullback_series, pullback_scan
from .paper_release_policy import identity, _hex
from .pullback_denial import _directory, _read, _write
from .pullback_research import _account
from .pullback_research_protocol import SCENES
from .pullback_runtime import _binding, _indices, _journal_context, _root
from .risk_gate import Policy
from .sizing import decimal_exact, exact

INITIAL = 2500


@dataclass(frozen=True)
class CapitalRef:
    root: Path
    checkpoint: str
    warehouse_fixture: bool = False
    series: bool = False
    scan: str | None = None


def _genesis(root, fd, scenario, storage, loss, warehouse_fixture, series, scan):
    if type(warehouse_fixture) is not bool or type(series) is not bool or (series and not warehouse_fixture):
        raise ValueError("explicit fixture selector required")
    _, cfg = _indices(0, scenario)
    _hex(storage)
    _hex(loss)
    protocol = "continuous_warehouse_fixture_v1" if warehouse_fixture else "continuous_generated_usd_v2"
    if series:
        protocol = pullback_series.PROTOCOL + "-" + identity(pullback_series.SCHEDULE)
    if scan is not None:
        if not series or type(scan) is not str or scan not in pullback_scan.MODES:
            raise ValueError("invalid intraday mode")
        protocol = pullback_scan.PROTOCOL + "-" + scan
    return dict(protocol=protocol, binding=_binding(root, fd),
                exit_stress=asdict(stress.allowance(cfg.costs, cfg.timing)),
                scenario=scenario, storage=storage, loss=loss, initial=INITIAL,
                profile=identity(dict(fx.PROFILE, initial_usd=INITIAL)),
                policy=identity(asdict(Policy())))


def initialize(root, *, journal, scenario, warehouse_fixture=False, series=False, scan=None):
    context = _journal_context(journal)
    snap = journal.snapshot()
    if (snap.mode != "two_loss_latch" or snap.entry_blocker or snap.closed_count
            or snap.checkpoint.sequence != 1 or snap.consecutive_losses):
        raise ValueError("fresh two-loss journal required")
    root = _root(root)
    with _directory(root) as fd:
        if os.listdir(fd):
            raise ValueError("fresh private account required")
        record = _genesis(root, fd, scenario, identity(context["loss_storage"]),
                          identity(context["loss_snapshot"]), warehouse_fixture, series, scan)
        _write(fd, "account.json", record)
        return CapitalRef(root, identity(record), warehouse_fixture, series, scan)


def _state(balance, peak, worst):
    if balance <= 0:
        raise ValueError("capital exhausted")
    peak = max(peak, balance)
    drawdown = peak - balance
    return dict(balance_usd=str(decimal_exact(balance)), peak_usd=str(decimal_exact(peak)),
                drawdown_usd=str(decimal_exact(drawdown)),
                max_drawdown_usd=str(decimal_exact(max(worst, drawdown))))


def _advance(state, net):
    if type(net) is not str or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", net):
        raise ValueError("invalid net settlement")
    return _state(exact(D(state["balance_usd"])) + exact(D(net)),
                  exact(D(state["peak_usd"])), exact(D(state["max_drawdown_usd"])))


def _begin(previous, plan, scene):
    _hex(plan)
    return dict(previous=previous, plan=plan, scene=scene)


def _replay(ref, fd, scene, scenario, pending=None):
    _hex(ref.checkpoint)
    record = _read(fd, "account.json")
    base = _genesis(ref.root, fd, scenario, record["storage"], record["loss"], ref.warehouse_fixture, ref.series, ref.scan)
    if identity(record) != identity(base):
        raise ValueError("wrong account genesis")
    head, loss = identity(base), base["loss"]
    state = _state(INITIAL, INITIAL, 0)
    review_required = False
    names = {"account.json"}
    cursor, tape = 0, None
    keys = {"begin", "receipt", "status", "net", "capital", "loss", "review_required"}
    if ref.scan:
        keys.update(("cursor", "scan_tape"))
    for i in range(scene):
        if review_required:
            raise ValueError("account advanced past exit stress breach")
        first, last = f"{i}.begin", f"{i}.end"
        names.update((first, last))
        begin = _read(fd, first)
        if identity(begin) != identity(_begin(head, begin["plan"], i)):
            raise ValueError("broken account chain")
        end = _read(fd, last)
        _hex(end["receipt"])
        _hex(end["loss"])
        if (set(end) != keys
                or type(end["review_required"]) is not bool
                or end["begin"] != identity(begin) or end["status"] not in ("closed", "entry_rejected")
                or (end["status"] == "entry_rejected" and
                    (end["net"] != "0" or end["loss"] != loss))):
            raise ValueError("invalid account outcome")
        if ref.scan:
            _hex(end["scan_tape"])
            if (type(end["cursor"]) is not int or end["cursor"] <= cursor
                    or tape not in (None, end["scan_tape"])):
                raise ValueError("invalid intraday continuation")
            cursor, tape = end["cursor"], end["scan_tape"]
        review_required = end["review_required"]
        state = _advance(state, end["net"])
        if state != end["capital"]:
            raise ValueError("inconsistent capital")
        head, loss = identity(end), end["loss"]
    if pending is not None:
        names.add(f"{scene}.begin")
        _read(fd, f"{scene}.begin", expected=pending)
    if set(os.listdir(fd)) != names or head != ref.checkpoint:
        raise ValueError("interrupted, stale or out-of-order account")
    if ref.scan:
        state.update(cursor=cursor, scan_tape=tape, day_start_usd=str(INITIAL))
    return dict(checkpoint=head, storage=base["storage"], loss=loss,
                review_required=review_required, **state)


def inspect(ref, scene, scenario, context):
    _indices(scene, scenario)
    if type(ref) is not CapitalRef:
        raise ValueError("continuous account required")
    days = ([day for _, day in pullback_series.SCHEDULE] if ref.series
            else [sc.day for sc in SCENES])
    if scene >= len(days) or (not ref.scan and scene and days[scene-1] >= days[scene]):
        raise ValueError("one generated case per increasing UTC day required")
    with _directory(_root(ref.root)) as fd:
        state = _replay(ref, fd, scene, scenario)
    if state["review_required"]:
        raise ValueError("exit stress breach requires review")
    if (state["storage"] != identity(context["loss_storage"])
            or state["loss"] != identity(context["loss_snapshot"])):
        raise ValueError("account and loss history disagree")
    return state


def account(now_ms, binding):
    balance = D(binding["balance_usd"])
    return replace(_account(now_ms), minimum_units=D(fx.PROFILE["minimum"]),
                   step_units=D(fx.PROFILE["step"]), maximum_units=D(fx.PROFILE["maximum"]),
                   margin_rate=decimal_exact(F(1, fx.PROFILE["first_tier_leverage"])),
                   equity=balance, free_margin=balance, day_start_equity=D(binding.get("day_start_usd", balance)),
                   peak_equity=D(binding["peak_usd"]))


def settlement(position, costs):
    units = exact(position.units)
    if units.denominator != 1 or units > fx.PROFILE["first_tier_limit"]:
        raise ValueError("unsupported EURUSD tier")
    fee = fx.commission(int(units), position.entry_points)
    if exact(fee) > units * F(costs.commission_points, fx.SCALE) + exact(costs.fixed_commission_usd):
        raise ValueError("commission exceeds sizing allowance")
    return replace(costs, commission_points=0, fixed_commission_usd=fee,
                   financing_debit_points=0, fixed_financing_usd=D(0))


def _check(ref, fd, scope, pending=None):
    if _replay(ref, fd, scope["scene"], scope["scenario"], pending) != scope["capital"]:
        raise ValueError("changed account history")


def claim(ref, scope, plan):
    scene = scope["scene"]
    with _directory(_root(ref.root)) as fd:
        _check(ref, fd, scope)
        _write(fd, f"{scene}.begin", _begin(ref.checkpoint, plan, scene))


def check_pending(ref, scope, plan):
    with _directory(_root(ref.root)) as fd:
        _check(ref, fd, scope, _begin(ref.checkpoint, plan, scope["scene"]))


def _outcome(ref, scope, receipt):
    begin = _begin(ref.checkpoint, receipt["plan_sha256"], scope["scene"])
    core = {k: v for k, v in receipt.items() if k != "capital_checkpoint"}
    trade = receipt["trade"]
    net = "0" if trade is None else trade["net_usd"]
    return dict(begin=identity(begin), receipt=identity(core), status=receipt["status"],
                review_required=receipt["exit_stress"]["review_required"],
                net=net, capital=_advance(scope["capital"], net), loss=receipt["loss_sha256"],
                **(dict(cursor=receipt["scan"]["end"], scan_tape=scope["tape_sha256"])
                   if ref.scan else {}))


def bind(ref, scope, receipt, loss):
    trade = receipt["trade"]
    if trade is not None:
        units = exact(D(trade["units"]))
        if (units.denominator != 1 or trade["entry_ms"] // 86400000 != trade["exit_ms"] // 86400000
                or D(trade["commission_usd"]) != fx.commission(int(units), trade["entry_points"])
                or D(trade["financing_debit_usd"]) != 0):
            raise ValueError("invalid intraday settlement")
    receipt.update(capital_previous=ref.checkpoint, loss_sha256=identity(asdict(loss)),
                   consecutive_losses=loss.consecutive_losses, loss_latched=loss.loss_latched,
                   capital=_advance(scope["capital"], trade["net_usd"] if trade else "0"))
    receipt["capital_checkpoint"] = identity(_outcome(ref, scope, receipt))


def finish(ref, scope, receipt):
    scene = scope["scene"]
    end = _outcome(ref, scope, receipt)
    if identity(end) != receipt["capital_checkpoint"] or receipt["capital"] != end["capital"]:
        raise ValueError("inconsistent account receipt")
    with _directory(_root(ref.root)) as fd:
        _check(ref, fd, scope, _begin(ref.checkpoint, receipt["plan_sha256"], scene))
        _write(fd, f"{scene}.end", end)
        _read(fd, f"{scene}.end", expected=end)


def verify_final(ref, scope, receipt):
    if (ref.checkpoint != receipt["capital_previous"]
            or identity(_outcome(ref, scope, receipt)) != receipt["capital_checkpoint"]):
        raise ValueError("mismatched account receipt")
    new = replace(ref, checkpoint=receipt["capital_checkpoint"])
    with _directory(_root(ref.root)) as fd:
        _replay(new, fd, scope["scene"] + 1, scope["scenario"])
    return new
