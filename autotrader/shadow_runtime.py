"""Bounded streaming paper experiment, isolated from broker accounts."""
import argparse
import json
import sys
from collections import deque
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path
from .execution_ledger import Ledger
from .risk_gate import Snapshot, Policy, assess
from .tick_execution import Tick, Costs

PERIOD=900000

def parse(line):
    if len(line)>4096:
        raise ValueError("oversized input")
    x=json.loads(line)
    if not isinstance(x,dict) or set(x)!={"ms","bid","ask"}:
        raise ValueError("expected integer ms,bid,ask")
    return Tick(x["ms"],x["bid"],x["ask"])

def run(ticks,ledger,initial=D("100"),minimum=D("1000"),step=D("1000"),
        policy=Policy(),costs=Costs(),lookback=20,max_ticks=1000000):
    if any(not isinstance(v,D) or not v.is_finite() or v<=0 for v in (initial,minimum,step)):
        raise ValueError("invalid simulated account")
    if type(lookback) is not int or not 2<=lookback<=500 or type(max_ticks) is not int or not 1<=max_ticks<=10000000:
        raise ValueError("invalid limits")
    # Fresh database only. Never silently reset an existing account.
    if ledger.db.execute("SELECT count(*) FROM reservations").fetchone()[0] or ledger.db.execute("SELECT count(*) FROM lifecycle WHERE event='shadow_start'").fetchone()[0]:
        raise ValueError("fresh simulation database required")
    ledger.arm_simulation()
    def record(event,oid,details):
        with ledger.transaction():
            ledger.event(event,oid,details)
    record("shadow_start",None,{"initial":str(initial),"minimum":str(minimum),"step":str(step)})
    balance=equity=peak=day_start=initial
    history=deque(maxlen=lookback)
    bar=None
    last=None
    day=None
    pending=position=exit_pending=None
    count=closed=rejected=0
    try:
        for tick in ticks:
            if count>=max_ticks:
                raise ValueError("tick limit reached")
            if not isinstance(tick,Tick) or last is not None and tick.ms<last:
                raise ValueError("invalid chronology")
            count+=1
            last=tick.ms
            bid,ask=D(tick.bid)/100000,D(tick.ask)/100000
            slip=D(costs.slippage_points)/100000
            commission=D(costs.commission_points)/100000
            today=datetime.fromtimestamp(tick.ms//1000,timezone.utc).date()
            if today!=day:
                day,day_start=today,equity
            bucket=tick.ms//PERIOD*PERIOD
            mid=tick.bid+tick.ask
            if bar is not None and bucket!=bar[0]:
                if bucket!=bar[0]+PERIOD:
                    history.clear()
                    pending=None
                else:
                    _,high,low,close=bar
                    if len(history)==lookback and position is None and pending is None and not ledger.halted():
                        side=1 if close>max(x[0] for x in history) else -1 if close<min(x[1] for x in history) else 0
                        if side:
                            pending=(bucket,side)
                    history.append((high,low))
                bar=None
            if bar is None:
                bar=[bucket,mid,mid,mid]
            else:
                bar[1]=max(bar[1],mid)
                bar[2]=min(bar[2],mid)
                bar[3]=mid
            if position is not None:
                oid,side,units,entry=position
                mark=(bid if side==1 else ask)-side*slip
                net=units*(side*(mark-entry)-commission)
                equity=balance+net
                peak=max(peak,equity)
                trigger=side*((bid if side==1 else ask)-entry)
                if exit_pending is None and (trigger<=D("-.001") or trigger>=D(".002")):
                    exit_pending=(tick.ms,"stop" if trigger<0 else "target")
                if exit_pending and tick.ms>exit_pending[0] and tick.ms>=exit_pending[0]+costs.latency_ms:
                    # Persist outcome before terminal state; incomplete sequence stays blocked.
                    record("shadow_exit",oid,{"ms":tick.ms,"net":str(net),"balance":str(equity),"reason":exit_pending[1]})
                    ledger.transition(oid,"simulated_closed","paper exit")
                    balance=equity
                    closed+=1
                    position=exit_pending=None
            if equity<=day_start*(1-policy.daily_loss_fraction) or equity<=peak*(1-policy.drawdown_fraction):
                if not ledger.halted():
                    ledger.halt("paper loss threshold")
                pending=None
                # Halt blocks new exposure; existing position continues simulated marking.
            if position is None and pending is not None:
                stamp,side=pending
                if tick.ms>stamp+costs.entry_expiry_ms or ledger.halted():
                    pending=None
                    rejected+=1
                elif tick.ms>stamp and tick.ms>=stamp+costs.latency_ms:
                    snap=Snapshot(equity,day_start,peak,equity,bid,ask,minimum,step,policy.max_units,D(1),D(".001"),2*slip+commission,tick.ms,tick.ms,tick.ms,True,True,False,True)
                    decision=assess(snap,policy)
                    if not decision.allowed or tick.ask-tick.bid>costs.max_spread_points:
                        rejected+=1
                        record("shadow_reject",None,{"ms":tick.ms,"reason":decision.reason if not decision.allowed else "spread"})
                    else:
                        oid="paper-"+str(stamp)
                        ledger.reserve(oid,side,snap,policy)
                        entry=(ask if side==1 else bid)+side*slip
                        if entry<=0:
                            raise ValueError("invalid entry")
                        record("shadow_entry",oid,{"ms":tick.ms,"price":str(entry),"units":str(decision.units)})
                        ledger.transition(oid,"simulated_open","paper fill")
                        position=(oid,side,decision.units,entry)
                        mark=(bid if side==1 else ask)-side*slip
                        equity=balance+decision.units*(side*(mark-entry)-commission)
                    pending=None
        result={"ticks":count,"closed":closed,"rejected":rejected,"balance":str(balance),"marked_equity":str(equity),"peak":str(peak),"open_position":position is not None,"broker_orders":0}
        record("shadow_end",None,result)
        return result
    finally:
        ledger.halt("paper runtime stopped")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ledger",type=Path,required=True)
    p.add_argument("--initial",type=D,default=D("100"))
    p.add_argument("--minimum",type=D,default=D("1000"))
    p.add_argument("--step",type=D,default=D("1000"))
    p.add_argument("--max-ticks",type=int,default=1000000)
    a=p.parse_args()
    if a.ledger.exists():
        p.error("fresh ledger required")
    a.ledger.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive file creation prevents two CLI launches sharing a fresh path.
    with a.ledger.open("xb"):
        pass
    def stream():
        while True:
            line=sys.stdin.readline(4097)
            if not line:
                break
            yield parse(line)
    with Ledger(a.ledger) as ledger:
        print(json.dumps(run(stream(),ledger,a.initial,a.minimum,a.step,max_ticks=a.max_ticks)))
if __name__=="__main__":
    main()
