"""AT-M008: fixed, synthetic matrix execution with exact group reporting.

No input paths, broker, historical loaders, candidate ranking, tuning or trade
authority. The digest check binds the supplied registration to the exact
generated tapes and environment; it cannot establish independent preregistration.
"""
from collections import Counter
from dataclasses import asdict
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
import platform
from pathlib import Path
from tempfile import TemporaryDirectory

from .market_conditions import TimedQuote
from .momentum_pullback import SPEC_SHA256, CompletedMid
from .pullback_execution import AccountFixture, PRICE_SCALE
from .pullback_loss import LossGatedPullbackExecutionCase
from .pullback_loss_journal import LossJournal, LOSS_LIMIT, PROTOCOL as LOSS_PROTOCOL
from .pullback_news import NewsGatedPullbackExecutionCase
from .pullback_confirmation import CONFIRMATIONS, PROTOCOL as CONFIRMATION_PROTOCOL
from .pullback_research_protocol import (
    PROTOCOL, VARIANTS, SCENARIOS, SCENES, SPLITS, EQUITY_USD, KEY,
    identity, specification,
)
from .pullback_research_tapes import generate
from .sizing import exact, decimal_exact

SOURCE_PARENT = "4621236aa9eb9945d90b825920040dda256054e5"
# Reviewed fixed code paths only, never an arbitrary file or data directory.
SOURCE_MODULES = (
    "pullback_research","pullback_research_protocol","pullback_research_tapes",
    "pullback_loss","pullback_loss_journal","pullback_news","pullback_execution",
    "pullback_confirmation","pullback_market_gate","momentum_pullback",
    "market_conditions","market_sessions","calendar_qualification","calendar_replay",
    "risk_gate","stressed_sizing","sizing","cost_accounting","tick_execution",
    "development_boundary","research_admission","candidate_spec","experiment_registry",
    "experiments",
)


def _source_hashes():
    root=Path(__file__).resolve().parent
    return {name+".py":sha256((root/(name+".py")).read_bytes()).hexdigest()
            for name in SOURCE_MODULES}


def _account(now):
    return AccountFixture(EQUITY_USD,EQUITY_USD,EQUITY_USD,EQUITY_USD,
        D(1000),D(1000),D(10000),D(1),now,True,True,False,True)


def _prepare():
    spec=specification()
    tapes={s.name:tuple(generate(scene,s) for scene in SCENES) for s in SCENARIOS}
    cells=[]
    for s in SCENARIOS:
        for v in VARIANTS:
            if v.candidate is None:
                policy=identity({"protocol":PROTOCOL,"control":"cash"})
                news_policy=None
            else:
                news_policy=NewsGatedPullbackExecutionCase(v.candidate,s.costs,s.timing,
                                                       tapes[s.name][0].timeline).report().policy_sha256
                policy=identity({"protocol":LOSS_PROTOCOL,"mode":v.loss_mode,
                        "loss_limit":LOSS_LIMIT,"input_policy_sha256":news_policy,
                        "reset":"checkpoint_bound_flat_fixture_permit",
                        "reserve_before_fill":True,"exit_independent":True})
            cells.append({"scenario":s.name,"variant":v.name,"policy_sha256":policy,
                          "news_policy_sha256":news_policy})
    manifest={"protocol":PROTOCOL,"source_parent":SOURCE_PARENT,
              "source_sha256":_source_hashes(),"python":platform.python_version(),
              "specification":spec,"specification_sha256":identity(spec),
              "setup_policy_sha256":SPEC_SHA256,"confirmation_protocol":CONFIRMATION_PROTOCOL,
              "confirmation_modes":list(CONFIRMATIONS),"cells":cells,
              "tapes":[{"scenario":s.name,"scene_id":t.scene_id,"sha256":t.sha256,
                       "regime":t.regime,"session":t.session,
                       "market_policy_sha256":t.gate_policy_sha256}
                       for s in SCENARIOS for t in tapes[s.name]]}
    return manifest,tapes


def prepare_registration():
    """Exact proposal bytes/digest for external recording before execution."""
    manifest,_=_prepare()
    return {"manifest":manifest,"registration_sha256":identity(manifest),
            "independent_approval":False,"research_accepted":False}


def _split(day):
    for name,lo,hi in SPLITS:
        if lo<=day<hi:
            return name
    raise ValueError("outside fixture splits")


def _ratio(value):
    return str(value.numerator)+"/"+str(value.denominator)


def _usd(value):
    return str(decimal_exact(value))


def _trade_values(trade):
    p=trade.position
    side=p.setup.side
    units=exact(p.units)
    if units<=0 or side not in (-1,1):
        raise ValueError("invalid completed fixture trade")
    price_risk=units*F(side*(p.entry_points-p.stop_points),PRICE_SCALE)
    if price_risk<=0:
        raise ValueError("invalid initial stop risk")
    gross,fees,financing,net=map(exact,(trade.gross_usd,trade.commission_usd,
                                        trade.financing_debit_usd,trade.net_usd))
    if gross!=units*F(side*(trade.exit_points-p.entry_points),PRICE_SCALE) or gross-fees-financing!=net:
        raise ValueError("fixture accounting mismatch")
    return {"entry_ms":p.entry_ms,"exit_ms":trade.exit_ms,"side":side,
        "entry_points":p.entry_points,"exit_points":trade.exit_points,"stop_points":p.stop_points,
        "units":_usd(units),"gross_usd":_usd(gross),"commission_usd":_usd(fees),
        "financing_debit_usd":_usd(financing),"net_usd":_usd(net),
        "net_pips":_ratio(net/units*10_000),"net_r":_ratio(net/price_risk),
        "initial_price_risk_usd":_usd(price_risk),
        "stressed_loss_usd":str(p.sizing.stressed_loss_usd),
        "loss_exceeds_stress_estimate":trade.loss_exceeds_stress_estimate,
        "exit_reason":trade.reason}


def _row(tape,status,reason,trade=None,**evidence):
    return {"scene_id":tape.scene_id,"year":tape.scene_id[:4],"split":_split(tape.scene_id),
            "formation_ms":tape.formation_ms,"regime":tape.regime,"session":tape.session,
            "tape_sha256":tape.sha256,"status":status,"reason":reason,
            "trade":_trade_values(trade) if trade is not None else None,**evidence}


def _case(v,s,tape,journal,policy):
    if v.candidate is None:
        return _row(tape,"cash","no_exposure")
    e=LossGatedPullbackExecutionCase(v.candidate,s.costs,s.timing,tape.timeline,
                                    journal=journal,case_id=tape.scene_id)
    r=e.report()
    if r.policy_sha256!=policy:
        raise ValueError("registered policy changed")
    for event in tape.events:
        if type(event) is CompletedMid:
            r=e.update_m1(event,asof_ms=event.available_ms)
        elif type(event) is TimedQuote:
            r=e.update_quote(event,account=_account(event.available_ms))
        else:
            raise ValueError("unexpected generated observation")
        if r.status in ("closed","entry_rejected"):
            break
    # End-of-tape does not manufacture a close or silently drop exposure.
    status=r.status
    if status in ("open","exit_pending"):
        status="unresolved_exposure"
    elif status=="entry_pending":
        status="pending_entry_at_end"
    elif status=="observing":
        status="no_completed_entry"
    snap=r.loss_snapshot
    return _row(tape,status,r.reason,r.trade,loss_journal_fault=r.loss_journal_fault,
                checkpoint=asdict(snap.checkpoint) if snap is not None else None,
                loss_latched=snap.loss_latched if snap is not None else None,
                active_reservation=snap.active_case_id if snap is not None else None)


def _metrics(rows):
    """Exact realized, additive group equity; never mark unresolved exposure zero."""
    stamps=[r["formation_ms"] for r in rows]
    if stamps!=sorted(set(stamps)):
        raise ValueError("nonchronological metrics")
    counts=Counter(r["status"] for r in rows)
    reasons=Counter(r["reason"] for r in rows)
    invalid=any(r["status"] in ("unresolved_exposure","pending_entry_at_end") or r.get("loss_journal_fault")
                or r.get("active_reservation") is not None for r in rows)
    gains=losses=running=peak=drawdown=F(0)
    pips=rs=gross=commission=financing=F(0)
    n=wins=flat=stress_breaches=0
    for row in rows:
        trade=row["trade"]
        if trade is None:
            if row["status"]=="closed":
                raise ValueError("missing closed-trade receipt")
            continue
        if row["status"]!="closed":
            raise ValueError("nonclosed trade in metrics")
        net=F(trade["net_usd"])
        n+=1
        wins+=net>0
        flat+=net==0
        stress_breaches+=trade["loss_exceeds_stress_estimate"]
        gains+=max(net,0)
        losses+=max(-net,0)
        running+=net
        peak=max(peak,running)
        drawdown=max(drawdown,peak-running)
        pips+=F(trade["net_pips"])
        rs+=F(trade["net_r"])
        gross+=F(trade["gross_usd"])
        commission+=F(trade["commission_usd"])
        financing+=F(trade["financing_debit_usd"])
    return {"opportunities":len(rows),"states":dict(sorted(counts.items())),
        "reasons":dict(sorted(reasons.items())),"complete":not invalid,
        "trades":n,"wins":wins,"losses":n-wins-flat,"flat":flat,
        "realized_net_usd":_usd(running),"gross_usd":_usd(gross),
        "commission_usd":_usd(commission),"financing_debit_usd":_usd(financing),
        "realized_max_drawdown_usd":_usd(drawdown),"stress_estimate_breaches":stress_breaches,
        "net_expectancy_usd":_ratio(running/n) if n and not invalid else None,
        "net_expectancy_pips":_ratio(pips/n) if n and not invalid else None,
        "net_expectancy_r":_ratio(rs/n) if n and not invalid else None,
        "profit_factor":_ratio(gains/losses) if losses and not invalid else None}


def _group(rows,name,labels):
    return {label:_metrics([r for r in rows if r[name]==label]) for label in labels}


def run_registered(expected_registration_sha256):
    """Replay exactly the registered fixed matrix using temporary fixture journals."""
    manifest,tapes=_prepare()
    registration=identity(manifest)
    if type(expected_registration_sha256) is not str or expected_registration_sha256!=registration:
        raise ValueError("registration mismatch; no replay performed")
    results=[]
    for s in SCENARIOS:
        for v in VARIANTS:
            spec=next(c for c in manifest["cells"] if c["scenario"]==s.name and c["variant"]==v.name)
            relevant=tapes[s.name]
            with TemporaryDirectory(prefix="at-m008-fixture-") as temp:
                if v.candidate is None:
                    rows=[_case(v,s,t,None,spec["policy_sha256"]) for t in relevant]
                else:
                    with LossJournal(Path(temp)/"pullback-loss-fixture",
                        journal_id=f"{s.name}-{v.name}",scope_sha256=spec["news_policy_sha256"],
                        mode=v.loss_mode,reset_key=KEY,now_ms=relevant[0].events[0].available_ms) as j:
                        rows=[_case(v,s,t,j,spec["policy_sha256"]) for t in relevant]
            results.append({**spec,"cases":rows,"overall":_metrics(rows),
                "by_split":_group(rows,"split",[x[0] for x in SPLITS]),
                "by_year":_group(rows,"year",sorted({r["year"] for r in rows})),
                "by_regime":_group(rows,"regime",sorted({r["regime"] for r in rows})),
                "by_session":_group(rows,"session",sorted({r["session"] for r in rows}))})
    complete=(len(results)==len(VARIANTS)*len(SCENARIOS) and
              all(r["overall"]["complete"] and len(r["cases"])==len(SCENES) for r in results))
    if _source_hashes()!=manifest["source_sha256"]:
        raise ValueError("source changed during fixture replay")
    output={"registration_sha256":registration,"manifest":manifest,"matrix":results,
            "comparison_complete":complete,"synthetic_only":True,
            "research_accepted":False,"trading_authorized":False,"selected_candidate":None}
    return {**output,"report_sha256":identity(output)}
