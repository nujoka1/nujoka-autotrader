"""Replay and validate frozen synthetic statistical controls, never market data.

Conditional coin-flip randomization is a direction-association test *only*
under this fixture's assignment design. Block-bootstrap percentiles are
descriptive diagnostics, not a general proof of positive market expectancy.
"""
from dataclasses import asdict
from hashlib import sha256
import random

from .statistical_fixture_protocol import canonical, protocol_sha256, specification
from .tick_execution import Costs, Intent, Tick, replay

EXPECTED_PROTOCOL_SHA256="47823001b7c9d3800269f7adeb5590b11e16c2b8e8c1a0e6679f851a735b5f53"
MAX_RECEIPT_BYTES=2*1024*1024


def _protocol():
    if protocol_sha256()!=EXPECTED_PROTOCOL_SHA256:
        raise ValueError("registered synthetic protocol changed")
    return specification()


def _folds(plan):
    n=plan["episodes"]
    train,purge,test,embargo=(plan[k] for k in ("train_episodes","purge_episodes",
                                             "test_episodes","embargo_episodes"))
    excluded=set()
    folds=[]
    for first in range(train+purge+1,n-test+2,test+embargo):
        available=[i for i in range(1,first-purge) if i not in excluded]
        if len(available)<train:
            raise ValueError("insufficient eligible training episodes")
        window={"train":available[-train:],
                "purged":list(range(first-purge,first)),
                "test":list(range(first,first+test)),
                "embargo":list(range(first+test,min(n+1,first+test+embargo)))}
        folds.append(window)
        excluded.update(window["embargo"])
    if not folds:
        raise ValueError("no complete test folds")
    return folds


def _episodes(plan):
    rng=random.Random(plan["generator_seed"])
    # The feature is emitted first, then the later path is constructed from
    # that feature. This deliberately planted predictability is not a strategy.
    return [{"episode":i,"feature_side":1 if rng.getrandbits(1) else -1,
             "uninformed_side":1 if rng.getrandbits(1) else -1}
            for i in range(1,plan["episodes"]+1)]


def _path(plan,episode,scenario):
    spec=plan["scenarios"][scenario]
    spread=spec["spread_points"]
    blocked=scenario=="stress" and episode["episode"]%spec["blocked_every"]==0
    if blocked:
        spread=spec["blocked_spread_points"]
    result=[]
    for ms,move in plan["ticks"]:
        if scenario=="stress":
            if episode["episode"]%spec["drop_quote_every"]==0 and ms==spec["drop_quote_ms"]:
                continue
            if (not blocked and episode["episode"]%spec["truncate_every"]==0
                    and ms>spec["truncate_after_ms"]):
                continue
        mid=plan["mid_points"]+episode["feature_side"]*move
        result.append(Tick(ms,mid-spread//2,mid+spread-spread//2))
    return tuple(result)


def _replay_episode(plan,episode,scenario):
    ticks=_path(plan,episode,scenario)
    costs=Costs(**plan["scenarios"][scenario]["costs"])
    outcomes={}
    for side in (0,-1,1):
        orders=() if side==0 else (Intent(side=side,**plan["intent"]),)
        raw=replay(ticks,orders,costs)
        if type(raw["marked_points"]) is not int:
            raise ValueError("unexpected marked points")
        # Keep every attempt and all execution state; no dropping open, expired,
        # no-trade or losing episodes. Each episode uses a fresh machine.
        outcomes[str(side)]=dict(raw,trades=[asdict(t) for t in raw["trades"]])
    cash=outcomes["0"]
    if cash["marked_points"]!=0 or cash["trades"] or cash["open_position"]:
        raise ValueError("cash control not flat")
    return {**episode,"scenario":scenario,"ticks":[asdict(t) for t in ticks],
            "outcomes":outcomes}


def _side(row,candidate):
    return {"cash":0,"uninformed":row["uninformed_side"],
            "planted":row["feature_side"]}[candidate]


def _outcome(row,candidate):
    return row["outcomes"][str(_side(row,candidate))]


def _score(rows,candidate):
    return sum(_outcome(row,candidate)["marked_points"] for row in rows)


def _selection(plan,fold,index):
    # Score only the training rows from the baseline, with fixed tie order.
    train_rows=[index[(i,"baseline")] for i in fold["train"]]
    scores={c:_score(train_rows,c) for c in plan["candidate_order"]}
    selected=max(plan["candidate_order"],key=scores.__getitem__)
    return {**fold,"training_scores":scores,"selected":selected,
            "test_marked_points":{scenario:_score(
                [index[(i,scenario)] for i in fold["test"]],selected)
                for scenario in plan["scenarios"]}}


def _randomization_pairs(rows):
    return [(r["outcomes"]["-1"]["marked_points"],r["outcomes"]["1"]["marked_points"])
            for r in rows]


def _randomization_probability(observed,pairs,draws,family_size):
    # One-sided conditional assignment test. Count ties against rejection
    # and use the Monte Carlo plus-one correction. Bonferroni does not assume
    # independence across the fixed comparisons.
    if (not pairs or not draws or family_size<1
            or any(len(draw)!=len(pairs) or any(bit not in (0,1) for bit in draw)
                   for draw in draws)):
        raise ValueError("invalid aligned randomization draws")
    exceed=sum(sum(pair[bit] for pair,bit in zip(pairs,draw))>=observed for draw in draws)
    denominator=len(draws)+1
    numerator=exceed+1
    return {"exceedances":exceed,"draws":len(draws),"p_numerator":numerator,
            "p_denominator":denominator,
            "adjusted_p_numerator":min(denominator,numerator*family_size),
            "adjusted_p_denominator":denominator}


def _block_sums(outcomes,folds,block):
    result=[]
    offset=0
    for fold in folds:
        length=len(fold["test"])
        if length%block:
            raise ValueError("test window must contain complete blocks")
        for start in range(offset,offset+length,block):
            result.append(sum(outcomes[start:start+block]))
        offset+=length
    if offset!=len(outcomes):
        raise ValueError("incomplete outcome series")
    return result


def _bootstrap_lower(block_sums,draws,percentile):
    if (not block_sums or not draws or not 0<=percentile<100
            or any(len(draw)!=len(block_sums) or any(not 0<=i<len(block_sums) for i in draw)
                   for draw in draws)):
        raise ValueError("invalid aligned bootstrap draws")
    totals=sorted(sum(block_sums[i] for i in draw) for draw in draws)
    return totals[len(totals)*percentile//100]


def evaluate():
    """Execute exactly the registered fixture family; a failure aborts all."""
    plan=_protocol()
    episodes=_episodes(plan)
    folds=_folds(plan)
    rows=[_replay_episode(plan,episode,scenario) for episode in episodes
          for scenario in plan["scenarios"]]
    index={(row["episode"],row["scenario"]):row for row in rows}
    test_ids=[i for fold in folds for i in fold["test"]]
    n=len(test_ids)
    blocks=n//plan["bootstrap_block_episodes"]
    rng=random.Random(plan["randomization_seed"])
    randomization=[tuple(rng.getrandbits(1) for _ in test_ids)
                   for _ in range(plan["randomization_draws"])]
    rng=random.Random(plan["bootstrap_seed"])
    bootstrap=[tuple(rng.randrange(blocks) for _ in range(blocks))
               for _ in range(plan["bootstrap_draws"])]
    comparisons={}
    for name in plan["comparisons"]:
        candidate,scenario=name.split(":")
        relevant=[index[(i,scenario)] for i in test_ids]
        outcomes=[_outcome(row,candidate) for row in relevant]
        points=[outcome["marked_points"] for outcome in outcomes]
        total=sum(points)
        probability=_randomization_probability(total,_randomization_pairs(relevant),
                                               randomization,len(plan["comparisons"]))
        lower=_bootstrap_lower(_block_sums(points,folds,plan["bootstrap_block_episodes"]),
                               bootstrap,plan["bootstrap_lower_percentile"])
        detected=(total>0 and lower>0
                  and probability["adjusted_p_numerator"]*plan["family_alpha_denominator"]
                  <=plan["family_alpha_numerator"]*probability["adjusted_p_denominator"])
        comparisons[name]={
            "episodes":n,"marked_total_points":total,
            "realized_total_points":sum(o["realized_points"] for o in outcomes),
            "closed_trades":sum(len(o["trades"]) for o in outcomes),
            "open_ends":sum(o["open_position"] for o in outcomes),
            "expired_entries":sum(o["expired_entries"] for o in outcomes),
            "pending_entries":sum(o["pending_entry"] for o in outcomes),
            "pending_exits":sum(o["pending_exit"] for o in outcomes),
            "zero_score_episodes":sum(x==0 for x in points),
            "bootstrap_lower_total_points":lower,
            "bootstrap_blocks":blocks,
            "randomization":probability,"synthetic_detected":detected,
        }
    controls_pass=(not any(comparisons["uninformed:"+s]["synthetic_detected"]
                           for s in plan["scenarios"])
                   and all(comparisons["planted:"+s]["synthetic_detected"]
                           for s in plan["scenarios"]))
    selection=[_selection(plan,fold,index) for fold in folds]
    fixture_identity=sha256(canonical([{"episode":r["episode"],
                    "scenario":r["scenario"],"feature_side":r["feature_side"],
                    "uninformed_side":r["uninformed_side"],"ticks":r["ticks"]}
                    for r in rows])).hexdigest()
    return {"protocol_sha256":EXPECTED_PROTOCOL_SHA256,"protocol":plan,
            "fixture_sha256":fixture_identity,"synthetic_only":True,
            "research_accepted":False,"trading_authorized":False,
            "test_episodes":test_ids,"replay_attempts":sum(len(r["outcomes"]) for r in rows),
            "family_comparisons":len(comparisons),"comparisons":comparisons,
            "controls_pass":controls_pass,"folds":selection,
            "selection_inference":"descriptive_only","replay_rows":rows}


def issue_receipt():
    payload=canonical(evaluate())
    if len(payload)>MAX_RECEIPT_BYTES:
        raise ValueError("synthetic receipt exceeds bound")
    return payload,sha256(payload).hexdigest()


def verify_receipt(payload,expected_sha256):
    """Exact recomputation only. Expected digest needs independent custody."""
    if (type(payload) is not bytes or not 0<len(payload)<=MAX_RECEIPT_BYTES
            or type(expected_sha256) is not str
            or sha256(payload).hexdigest()!=expected_sha256):
        raise ValueError("synthetic receipt fingerprint mismatch")
    if issue_receipt()!=(payload,expected_sha256):
        raise ValueError("synthetic receipt replay mismatch")
