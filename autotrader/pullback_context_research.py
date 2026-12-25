"""Paired AT-M009 synthetic ablation; no historical or arbitrary data input."""
from dataclasses import asdict
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .cross_market_context import BAR_MS, INSTRUMENTS, POLICY_SHA256, ContextBar
from .market_conditions import TimedQuote
from .momentum_pullback import CompletedMid
from .pullback_context import ContextGatedPullbackExecutionCase, policy_identity
from .pullback_loss_journal import LossJournal
from .pullback_research import (
    _prepare as prepare_m008, _case as replay_control, _row, _metrics, _group,
    _account, _usd, _ratio, _source_hashes as m008_source_hashes,
)
from .pullback_research_protocol import SCENES, SCENARIOS, SPLITS, VARIANTS, KEY, identity
from .pullback_research_tapes import Tape

PROTOCOL = "pullback_cross_market_ablation_fixture_v1"
SOURCE_PARENT = "68e1f4feb428a4e1d41a8b36e4f2f826719755ab"
CONTROL = next(v for v in VARIANTS if v.name=="primary")
ARMS = ("no_context","context_majority")
# Fixed patterns assigned before replay. They are not observed correlations.
PATTERNS = (
    "aligned","opposed","aligned","missing","aligned","stale","mixed",
    "aligned","late","aligned",
)


def generate_context(scene,tape):
    if type(tape) is not Tape or scene not in SCENES or scene.day!=tape.scene_id:
        raise ValueError("unregistered generated scene")
    pattern=PATTERNS[SCENES.index(scene)]
    current=tape.formation_ms//BAR_MS*BAR_MS
    events=[]
    for index,instrument in enumerate(INSTRUMENTS):
        # Independent fixture prices in each specified instrument's native
        # doubled-point grid, compared only via signed fractional return.
        initial=2*instrument.points_per_price*(140 if instrument.symbol=="USDJPY" else 1)
        aligned=(pattern!="opposed" or index<2) and (pattern!="mixed" or index<3)
        change=scene.side*instrument.eurusd_orientation*(1 if aligned else -1)*20
        latest=current-BAR_MS if pattern=="stale" else current
        events.append(ContextBar(instrument.symbol,latest-BAR_MS,latest-BAR_MS+1000,
                                 initial,instrument.points_per_price,True))
        if pattern=="missing" and index==4:
            continue
        arrival=latest+1000
        if pattern=="late" and index==0:
            arrival=tape.formation_ms+1000
        events.append(ContextBar(instrument.symbol,latest,arrival,initial+change,
                                 instrument.points_per_price,True))
    return pattern,tuple(sorted(events,key=lambda e:(e.available_ms,e.symbol)))


def _sources():
    root=Path(__file__).resolve().parent
    selected=("cross_market_context.py","pullback_context.py","pullback_context_research.py")
    return {**m008_source_hashes(),**{
        path:sha256((root/path).read_bytes()).hexdigest() for path in selected}}


def _prepare():
    base,tapes=prepare_m008()
    context={}
    cells=[]
    for scenario in SCENARIOS:
        baseline=next(c for c in base["cells"] if c["scenario"]==scenario.name and c["variant"]=="primary")
        for arm in ARMS:
            cells.append({**baseline,"variant":arm,"policy_sha256":(
                baseline["policy_sha256"] if arm=="no_context" else policy_identity(baseline["policy_sha256"]))})
        for scene,tape in zip(SCENES,tapes[scenario.name],strict=True):
            pattern,events=generate_context(scene,tape)
            context[(scenario.name,scene.day)]=(pattern,events)
    manifest={"protocol":PROTOCOL,"source_parent":SOURCE_PARENT,"source_sha256":_sources(),
              "m008_registration_sha256":identity(base),"m008_primary_tape_hashes":base["tapes"],
              "context_policy_sha256":POLICY_SHA256,"arms":list(ARMS),
              "pattern_schedule":list(zip([s.day for s in SCENES],PATTERNS)),
              "cells":cells,"case_budget":len(SCENES)*len(SCENARIOS)*len(ARMS),
              "context_tapes":[{"scenario":s.name,"scene_id":scene.day,
                "pattern":context[(s.name,scene.day)][0],"sha256":identity([
                    asdict(b) for b in context[(s.name,scene.day)][1]])}
                    for s in SCENARIOS for scene in SCENES],
              "tie_order":"context receipts first at equal availability, then primary events",
              "independent_approval":False,"synthetic_only":True,
              "selection":"none; complete paired cases, no tuning"}
    # Use canonical JSON-compatible manifest values (no tuples in fields).
    manifest["pattern_schedule"]=[list(pair) for pair in manifest["pattern_schedule"]]
    return manifest,tapes,context


def prepare_registration():
    manifest,_,_=_prepare()
    return {"manifest":manifest,"registration_sha256":identity(manifest),
            "research_accepted":False,"independent_approval":False}


def _context_case(s,tape,journal,policy,events):
    e=ContextGatedPullbackExecutionCase(CONTROL.candidate,s.costs,s.timing,tape.timeline,
                                       journal=journal,case_id=tape.scene_id)
    r=e.report()
    if r.policy_sha256!=policy:
        raise ValueError("registered context policy changed")
    index=0
    for event in tape.events:
        while index<len(events) and events[index].available_ms<=event.available_ms:
            # Never submit a future observation. Same-instant tie order is
            # fixed in the proposal; no retroactive application is permitted.
            e.update_context(events[index])
            index+=1
        if type(event) is CompletedMid:
            r=e.update_m1(event,asof_ms=event.available_ms)
        elif type(event) is TimedQuote:
            r=e.update_quote(event,account=_account(event.available_ms))
        else:
            raise ValueError("unexpected primary event")
        if r.status in ("closed","entry_rejected"):
            break
    status={"open":"unresolved_exposure","exit_pending":"unresolved_exposure",
            "entry_pending":"pending_entry_at_end","observing":"no_completed_entry"}.get(r.status,r.status)
    snap=r.loss_snapshot
    return _row(tape,status,r.reason,r.trade,loss_journal_fault=r.loss_journal_fault,
                checkpoint=asdict(snap.checkpoint) if snap else None,
                loss_latched=snap.loss_latched if snap else None,
                active_reservation=snap.active_case_id if snap else None,
                context_receipts={stage:asdict(receipt) if receipt is not None else None
                    for stage,receipt in (("formation",r.formation_context),
                         ("confirmation",r.confirmation_context),("pending",r.latest_pending_context))},
                pending_context_checks=r.pending_context_checks,
                consumed_context_bars=index)


def _paired(control,qualified):
    if len(control)!=len(qualified):
        raise ValueError("incomplete paired cases")
    # Validate whole-arm chronology as well as each pair.
    _metrics(control)
    _metrics(qualified)
    pairs=[]
    for a,b in zip(control,qualified,strict=True):
        if (a["scene_id"],a["tape_sha256"],a["context_tape_sha256"])!=(
                b["scene_id"],b["tape_sha256"],b["context_tape_sha256"]):
            raise ValueError("paired fixture mismatch")
        pair_ok=_metrics([a])["complete"] and _metrics([b])["complete"]
        # On a completed abstention, cash contribution is zero. An unresolved
        # case is not zero, and no delta is reported for it.
        def contribution(row):
            return Fraction(row["trade"]["net_usd"]) if row["trade"] else Fraction(0)
        pairs.append({"scene_id":a["scene_id"],"control_status":a["status"],
                      "context_status":b["status"],"control_reason":a["reason"],
                      "context_reason":b["reason"],"complete":pair_ok,
                      "net_delta_usd":_usd(contribution(b)-contribution(a)) if pair_ok else None})
    return pairs


def run_registered(expected_registration_sha256):
    manifest,tapes,contexts=_prepare()
    reg=identity(manifest)
    if type(expected_registration_sha256) is not str or expected_registration_sha256!=reg:
        raise ValueError("registration mismatch; no context replay performed")
    results=[]
    for s in SCENARIOS:
        arms={}
        for arm in ARMS:
            spec=next(c for c in manifest["cells"] if c["variant"]==arm and c["scenario"]==s.name)
            rows=[]
            with TemporaryDirectory(prefix="at-m009-fixture-") as temp:
                with LossJournal(Path(temp)/"pullback-loss-fixture",journal_id=f"{s.name}-{arm}",
                    scope_sha256=spec["news_policy_sha256"],mode=CONTROL.loss_mode,
                    reset_key=KEY,now_ms=tapes[s.name][0].events[0].available_ms) as j:
                    for tape in tapes[s.name]:
                        pattern,events=contexts[(s.name,tape.scene_id)]
                        row=(replay_control(CONTROL,s,tape,j,spec["policy_sha256"])
                             if arm=="no_context" else _context_case(s,tape,j,spec["policy_sha256"],events))
                        row.update(context_pattern=pattern,context_tape_sha256=identity([asdict(b) for b in events]))
                        rows.append(row)
            arms[arm]={**spec,"cases":rows,"overall":_metrics(rows),
                       "by_split":_group(rows,"split",[x[0] for x in SPLITS]),
                       "by_year":_group(rows,"year",sorted({r["year"] for r in rows})),
                       "by_regime":_group(rows,"regime",sorted({r["regime"] for r in rows})),
                       "by_session":_group(rows,"session",sorted({r["session"] for r in rows}))}
        pairs=_paired(arms["no_context"]["cases"],arms["context_majority"]["cases"])
        complete=len(pairs)==len(SCENES) and all(p["complete"] for p in pairs)
        delta=sum((Fraction(p["net_delta_usd"]) for p in pairs if p["complete"]),Fraction(0))
        results.append({"scenario":s.name,"arms":arms,"pairs":pairs,
                        "complete":complete,"paired_net_delta_usd":_usd(delta) if complete else None,
                        "mean_delta_per_opportunity_usd":_ratio(delta/len(pairs)) if complete else None})
    if _sources()!=manifest["source_sha256"]:
        raise ValueError("source changed during context replay")
    output={"manifest":manifest,"registration_sha256":reg,"results":results,
            "comparison_complete":len(results)==len(SCENARIOS) and all(r["complete"] for r in results),
            "synthetic_only":True,"research_accepted":False,"trading_authorized":False,
            "selected_candidate":None}
    return {**output,"report_sha256":identity(output)}
