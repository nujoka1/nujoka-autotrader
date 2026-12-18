"""Offline EURUSD/USD capital-aware replay; hypothetical instrument limits."""
import argparse
import json
from collections import Counter
from dataclasses import dataclass,asdict
from decimal import Decimal as D
from pathlib import Path
from datetime import date
from .risk_gate import Policy,Snapshot,assess
from .tick_execution import Tick,Intent,Costs
from .research_replay import signals,candle_rows,millis
from .warehouse import sha
from .qdm_bulk import months
from .process_history import publish
from .development_boundary import development_month, guard_paths, check_manifest_month

SCALE=D(100000)

@dataclass(frozen=True)
class Account:
    initial:D=D("100")
    minimum:D=D("1000")
    step:D=D("1000")
    maximum:D=D("10000")
    margin_rate:D=D("1")
    def __post_init__(self):
        if any(not isinstance(x,D) or not x.is_finite() or x<=0 for x in vars(self).values()) or self.minimum>self.maximum or self.margin_rate>1:
            raise ValueError("invalid hypothetical account")

def replay_capital(ticks,intents,account=Account(),policy=Policy(),costs=Costs()):
    balance=equity=peak=day_start=account.initial
    drawdown=drawdown_fraction=D(0)
    day=None
    last=None
    position=pending=exit_pending=None
    orders=iter(intents)
    prev_order=-1
    def advance():
        nonlocal prev_order
        o=next(orders,None)
        if o is not None:
            if not isinstance(o,Intent) or o.ms<=prev_order:
                raise ValueError("invalid intent sequence")
            prev_order=o.ms
        return o
    order=advance()
    rejected=Counter()
    trades=[]
    halted=False
    count=0
    max_margin=D(0)
    for t in ticks:
        if not isinstance(t,Tick) or last is not None and t.ms<last:
            raise ValueError("invalid tick sequence")
        last=t.ms
        count+=1
        today=t.ms//86400000
        if today!=day:
            day=today
            day_start=equity
        while order is not None and order.ms<=t.ms:
            if halted:
                rejected["halted"]+=1
            elif position is not None or pending is not None:
                rejected["busy"]+=1
            else:
                pending=order
            order=advance()
        if position is not None:
            intent,entry_ms,entry,units=position
            mark=t.bid if intent.side==1 else t.ask
            move=intent.side*(mark-entry)
            liquidation=mark-intent.side*costs.slippage_points
            if liquidation<=0:
                raise ValueError("invalid simulated liquidation")
            pnl=units*D(intent.side*(liquidation-entry)-costs.commission_points)/SCALE
            equity=balance+pnl
            margin=units*D(t.ask)/SCALE*max(account.margin_rate,1/policy.max_leverage)
            max_margin=max(max_margin,margin)
            if exit_pending is None:
                if move<=-intent.stop_points or move>=intent.target_points:
                    exit_pending=(t.ms,"stop" if move<0 else "target")
                elif equity<=margin:
                    exit_pending=(t.ms,"margin_stress")
                    halted=True
            if exit_pending and t.ms>exit_pending[0] and t.ms>=exit_pending[0]+costs.latency_ms:
                balance=equity
                trades.append({"entry_ms":entry_ms,"exit_ms":t.ms,"side":intent.side,"units":str(units),"net_usd":str(pnl),"balance_usd":str(balance),"reason":exit_pending[1]})
                position=exit_pending=None
        elif pending is not None:
            if t.ms>pending.ms+costs.entry_expiry_ms:
                rejected["expired"]+=1
                pending=None
            elif t.ms>pending.ms and t.ms>=pending.ms+costs.latency_ms and t.ask-t.bid<=costs.max_spread_points:
                snap=Snapshot(equity,day_start,peak,equity,D(t.bid)/SCALE,D(t.ask)/SCALE,account.minimum,account.step,account.maximum,account.margin_rate,D(pending.stop_points)/SCALE,D(2*costs.slippage_points+costs.commission_points)/SCALE,t.ms,t.ms,t.ms,True,True,halted,True)
                decision=assess(snap,policy)
                if not decision.allowed:
                    rejected[decision.reason]+=1
                else:
                    entry=(t.ask if pending.side==1 else t.bid)+pending.side*costs.slippage_points
                    mark=(t.bid if pending.side==1 else t.ask)-pending.side*costs.slippage_points
                    if min(entry,mark)<=0:
                        raise ValueError("invalid simulated entry")
                    position=(pending,t.ms,entry,decision.units)
                    equity=balance+decision.units*D(pending.side*(mark-entry)-costs.commission_points)/SCALE
                    max_margin=max(max_margin,decision.estimated_margin)
                pending=None
        peak=max(peak,equity)
        drawdown=max(drawdown,peak-equity)
        drawdown_fraction=max(drawdown_fraction,(peak-equity)/peak)
        if equity<=day_start*(1-policy.daily_loss_fraction) or equity<=peak*(1-policy.drawdown_fraction):
            halted=True
            if pending is not None:
                rejected["halted"]+=1
                pending=None
    future=0
    while order is not None:
        future+=1
        order=advance()
    return {"ticks":count,"initial_usd":str(account.initial),"balance_usd":str(balance),"equity_usd":str(equity),"return_fraction":str((equity-account.initial)/account.initial),"max_drawdown_usd":str(drawdown),"max_drawdown_fraction":str(drawdown_fraction),"max_estimated_margin_usd":str(max_margin),"trades":trades,"rejections":dict(rejected),"halted":halted,"open_position":position is not None,"pending_entry":pending is not None,"pending_exit":exit_pending is not None,"future_signals":future}

def run_month(w,c,first,last,account=Account(),policy=Policy(),costs=Costs(),regime=False):
    if type(last) is not date:
        raise ValueError("inclusive month end required")
    development_month(first,last)
    guard_paths(w,first,("manifest.json","ticks.parquet"))
    guard_paths(c,first,("manifest.json","15_mid.csv"))
    wm=json.loads((w/"manifest.json").read_text())
    check_manifest_month(wm,first)
    cm=json.loads((c/"manifest.json").read_text())
    check_manifest_month(cm,first)
    import pyarrow.parquet as pq
    p=w/"ticks.parquet"
    b=c/"15_mid.csv"
    if any(m["start"]!=str(first) or m["end_inclusive"]!=str(last) for m in (wm,cm)) or wm["timezone"]!="UTC" or wm["price_scale"]!=100000 or cm["price_scale"]!=200000 or wm["rows"]!=cm["ticks"] or sha(p)!=wm["parquet_sha256"] or cm["source_sha256"]!=wm["parquet_sha256"] or sha(b)!=cm["outputs"]["15_mid.csv"]:
        raise ValueError("input provenance mismatch")
    from datetime import datetime,timezone,timedelta
    start=millis(datetime.combine(first,datetime.min.time(),timezone.utc))
    end=millis(datetime.combine(last+timedelta(days=1),datetime.min.time(),timezone.utc))
    def ticks():
        for batch in pq.ParquetFile(p).iter_batches(batch_size=65536,columns=["timestamp","bid_points","ask_points"]):
            for t,bid,ask in zip(*(batch.column(i).to_pylist() for i in range(3))):
                ms=millis(t)
                if not start<=ms<end:
                    raise ValueError("tick outside interval")
                yield Tick(ms,bid,ask)
    def bars():
        for row in candle_rows(b):
            if not start<=row[0]<end:
                raise ValueError("bar outside interval")
            yield row
    result=replay_capital(ticks(),signals(bars(),regime_filter=regime),account,policy,costs)
    if result["ticks"]!=wm["rows"] or sha(p)!=wm["parquet_sha256"] or sha(b)!=cm["outputs"]["15_mid.csv"]:
        raise ValueError("input changed")
    return {"protocol":"capital_month_v1","account":{k:str(v) for k,v in asdict(account).items()},"policy":{k:str(v) for k,v in asdict(policy).items()},"costs":asdict(costs),"regime_filter":regime,"start":str(first),"end_inclusive":str(last),"tick_sha256":wm["parquet_sha256"],"candle_sha256":cm["outputs"]["15_mid.csv"],"research_accepted":False,"calendar_reconciled":False,"result":result}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--month",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--regime-filter",action="store_true")
    a=p.parse_args()
    first=date.fromisoformat(a.month+"-01")
    if not date(2016,12,1)<=first<date(2025,1,1):
        p.error("development period only")
    import calendar
    last=first.replace(day=calendar.monthrange(first.year,first.month)[1])
    key=first.strftime("%Y/%m")
    if a.output.exists():
        p.error("existing report")
    report=run_month(Path("data/parquet/EURUSD")/key,Path("data/candles/EURUSD")/key,first,last,regime=a.regime_filter)
    publish(a.output,report)
    print(json.dumps({k:v for k,v in report["result"].items() if k!="trades"},indent=2))

if __name__=="__main__":
    main()

