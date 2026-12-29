"""Offline FxPro EURUSD minimum-size checks and pinned USD 100 fixture history.

No balance input, market reader, order interface, or executable permission.
The fixed profile cannot fund the minimum trade under the existing policy.
"""
from dataclasses import asdict, dataclass, replace
from decimal import Decimal as D
from fractions import Fraction as F
import os
from pathlib import Path
from types import MappingProxyType

from .paper_release_policy import identity, _hex
from .pullback_denial import _directory, _read, _write
from .pullback_execution import _mark, _stop
from .pullback_research import _account
from .pullback_research_protocol import SCENES, SCENARIOS
from .pullback_runtime import _binding, _root
from .risk_gate import Policy
from .sizing import decimal_exact, exact

# Captured from the demo symbol panel, 2026-12-29. Step from published terms.
PROFILE = MappingProxyType(dict(version="fxpro_ctrader_eurusd_usd_20261229_v1", lot=100_000,
               minimum=1000, step=1000, maximum=50_000_000,
               first_tier_limit=1_000_000, first_tier_leverage=10_000,
               commission_per_million_usd=35, long_pips="-0.89", short_pips="0.19",
               triple_weekday=2, initial_usd=100))
SCALE = 100_000


def _volume(units):
    if (type(units) is not int
            or not PROFILE["minimum"] <= units <= PROFILE["maximum"]
            or units % PROFILE["step"]):
        raise ValueError("invalid EURUSD volume")


def commission(units, entry_points):
    """Unrounded USD round trip, both sides converted at the entry fill."""
    _volume(units)
    if type(entry_points) is not int or entry_points <= 0:
        raise ValueError("invalid EURUSD fill")
    return decimal_exact(F(2 * PROFILE["commission_per_million_usd"] * units * entry_points,
                           SCALE * 1_000_000))


def swap(units, side, weekdays):
    """Signed USD for explicit rollover events, Monday=0, Wednesday=2."""
    _volume(units)
    if (type(side) is not int or side not in (-1, 1) or type(weekdays) is not tuple
            or any(type(day) is not int or not 0 <= day <= 4 for day in weekdays)):
        raise ValueError("invalid side or rollover weekday")
    weight = sum(3 if day == PROFILE["triple_weekday"] else 1 for day in weekdays)
    rate = exact(D(PROFILE["long_pips" if side == 1 else "short_pips"]))
    return decimal_exact(rate * units * weight / 10_000)


def account(now_ms, binding):
    if type(binding["balance_usd"]) is not int or binding["balance_usd"] != PROFILE["initial_usd"]:
        raise ValueError("invalid virtual capital")
    equity = D(binding["balance_usd"])
    return replace(_account(now_ms), equity=equity, day_start_equity=equity,
                   peak_equity=equity, free_margin=equity,
                   minimum_units=D(PROFILE["minimum"]), step_units=D(PROFILE["step"]),
                   maximum_units=D(PROFILE["maximum"]),
                   margin_rate=decimal_exact(F(1, PROFILE["first_tier_leverage"])))


def minimum_check(quote, setup, costs):
    """Independent cost attribution at the strategy's attempted entry only."""
    policy = Policy()
    units = PROFILE["minimum"]
    side = setup.side
    entry = (quote.ask_points if side == 1 else quote.bid_points) + side * costs.entry_slippage_points
    stop = side * (_mark(quote, side) - _stop(setup))
    spread = quote.ask_points - quote.bid_points
    if stop <= 0 or spread < 0 or units > PROFILE["first_tier_limit"]:
        raise ValueError("unsupported entry")
    fee = exact(commission(units, entry))
    notional = F(units * quote.ask_points, SCALE)
    broker_margin = notional / PROFILE["first_tier_leverage"]
    required = max(broker_margin, notional / exact(policy.max_leverage))
    equity = PROFILE["initial_usd"]
    budget = equity * exact(policy.risk_fraction)
    available = (equity - costs.fixed_cost) * (1 - exact(policy.margin_reserve_fraction))
    price_risk = F(units * (stop + spread), SCALE)
    slip = F(units * (costs.entry_slippage_points + costs.exit_slippage_points), SCALE)
    # No rolling during the registered intraday cases. Do not add the old
    # hypothetical commission and financing a second time to broker pricing.
    model_loss = price_risk + slip + fee + units * costs.additional_loss
    fixture_loss = price_risk + units * (costs.base_extra + costs.additional_loss) + costs.fixed_cost
    amounts = dict(commission=fee, spread=F(units * spread, SCALE), slippage=slip,
                   mark_to_stop=F(units * stop, SCALE), gap_and_extra=units * costs.additional_loss,
                   swap=F(0), broker_margin=broker_margin, policy_margin=required,
                   usable_margin=available, risk_budget=budget,
                   broker_model_loss=model_loss, fixture_loss=fixture_loss)
    return dict(units=units, entry_points=entry, side=side, asof_ms=quote.available_ms,
                margin_blocked=required > available, broker_risk_blocked=model_loss > budget,
                fixture_risk_blocked=fixture_loss > budget,
                usd={k: str(decimal_exact(v)) for k, v in amounts.items()})


@dataclass(frozen=True)
class AccountRef:
    root: Path
    checkpoint: str


def _genesis(root, fd, scenario):
    if type(scenario) is not int or not 0 <= scenario < len(SCENARIOS):
        raise ValueError("invalid scenario")
    return dict(binding=_binding(root, fd), scenario=scenario,
                profile_sha256=identity(dict(PROFILE)), policy_sha256=identity(asdict(Policy())),
                balance_usd=100, peak_usd=100, day_start_usd=100, free_margin_usd=100)


def initialize(root, *, scenario):
    """One fresh owner-only directory per independent stress path."""
    root = _root(root)
    with _directory(root) as fd:
        if os.listdir(fd):
            raise ValueError("fresh account directory required")
        record = _genesis(root, fd, scenario)
        _write(fd, "account.json", record)
        return AccountRef(root, identity(record))


def _replay(ref, fd, scene, scenario, pending=None):
    if type(scene) is not int or not 0 <= scene <= len(SCENES):
        raise ValueError("invalid account sequence")
    _hex(ref.checkpoint)
    expected = _genesis(ref.root, fd, scenario)
    _read(fd, "account.json", expected=expected)
    head = identity(expected)
    names = {"account.json"}
    for i in range(scene):
        first, last = f"{i}.begin", f"{i}.end"
        names.update((first, last))
        begin = _read(fd, first)
        _hex(begin["plan"])
        if identity(begin) != identity(dict(previous=head, plan=begin["plan"], scene=i)):
            raise ValueError("conflicting account claim")
        end = _read(fd, last)
        _hex(end["receipt"])
        if identity(end) != identity(dict(begin=identity(begin), receipt=end["receipt"],
                                         status="entry_rejected", balance_usd=100)):
            raise ValueError("conflicting account outcome")
        head = identity(end)
    if pending is not None:
        names.add(f"{scene}.begin")
        _read(fd, f"{scene}.begin", expected=pending)
    if set(os.listdir(fd)) != names or head != ref.checkpoint:
        raise ValueError("stale, interrupted or out-of-order virtual account")
    return dict(binding=expected["binding"], checkpoint=head,
                profile_sha256=expected["profile_sha256"], balance_usd=expected["balance_usd"])


def inspect(ref, scene, scenario):
    if type(ref) is not AccountRef or type(scene) is not int or not 0 <= scene < len(SCENES):
        raise ValueError("invalid virtual account or scene")
    with _directory(_root(ref.root)) as fd:
        return _replay(ref, fd, scene, scenario)


def claim(ref, scope, plan):
    scene = scope["scene"]
    with _directory(_root(ref.root)) as fd:
        if _replay(ref, fd, scene, scope["scenario"]) != scope["virtual"]:
            raise ValueError("virtual account changed")
        # O_EXCL serializes attempts, including two separately signed plans.
        _write(fd, f"{scene}.begin", dict(previous=ref.checkpoint, plan=plan, scene=scene))


def _outcome(ref, scope, receipt):
    begin = dict(previous=ref.checkpoint, plan=receipt["plan_sha256"], scene=scope["scene"])
    core = {k: v for k, v in receipt.items() if k != "virtual_checkpoint"}
    end = dict(begin=identity(begin), receipt=identity(core),
               status="entry_rejected", balance_usd=100)
    return begin, end


def next_checkpoint(ref, scope, receipt):
    return identity(_outcome(ref, scope, receipt)[1])


def verify_final(ref, scope, receipt):
    """Check the current head. Older receipts cannot attest a later balance."""
    if (ref.checkpoint != receipt["virtual_previous"]
            or next_checkpoint(ref, scope, receipt) != receipt["virtual_checkpoint"]):
        raise ValueError("account receipt mismatch")
    new = AccountRef(ref.root, receipt["virtual_checkpoint"])
    with _directory(_root(ref.root)) as fd:
        _replay(new, fd, scope["scene"] + 1, scope["scenario"])
    return new


def finish(ref, scope, receipt):
    """Only a proven no-fill outcome can advance this account profile."""
    scene = scope["scene"]
    if (receipt["status"] != "entry_rejected" or receipt["trade"] is not None
            or receipt["checkpoint"]["sequence"] != 1 or receipt["equity_usd"] != 100):
        raise ValueError("unexpected virtual exposure")
    begin, end = _outcome(ref, scope, receipt)
    if identity(end) != receipt["virtual_checkpoint"]:
        raise ValueError("virtual checkpoint mismatch")
    with _directory(_root(ref.root)) as fd:
        if _replay(ref, fd, scene, scope["scenario"], begin) != scope["virtual"]:
            raise ValueError("virtual account changed during replay")
        _write(fd, f"{scene}.end", end)
        _read(fd, f"{scene}.end", expected=end)
