"""Offline monthly breakout benchmark; no broker or account integration."""
import argparse
import csv
import json
from collections import deque
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from .tick_execution import Tick, Intent, Costs, replay_many
from .warehouse import sha
from .regime import RegimeClassifier
from .development_boundary import (
    check_manifest_month, development_month, guard_paths, guard_legacy_unnamed,
    infer_month, parse_month, path_month, guard_new_report,
)

EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)

def millis(t):
    if t.tzinfo is None or t.utcoffset()!=timedelta(0):
        raise ValueError("UTC required")
    return (t-EPOCH)//timedelta(milliseconds=1)

def signals(rows,lookback=20,stop_points=100,target_points=200,regime_filter=False):
    if type(lookback) is not int or not 2<=lookback<=500:
        raise ValueError("invalid lookback")
    history=deque(maxlen=lookback)
    classifier=RegimeClassifier() if regime_filter else None
    previous=None
    period=15*60*1000
    for stamp,o,h,l,c,n in rows:
        if any(type(v) is not int for v in (stamp,o,h,l,c,n)) or stamp%period or not 0<l<=min(o,c)<=max(o,c)<=h or n<=0:
            raise ValueError("invalid candle")
        if previous is not None:
            if stamp<=previous:
                raise ValueError("nonincreasing candle times")
            if stamp!=previous+period:
                history.clear()
        previous=stamp
        regime=classifier.update(stamp,o,h,l,c,n) if classifier else None
        if len(history)==lookback:
            side=1 if c>max(x[0] for x in history) else -1 if c<min(x[1] for x in history) else 0
            if side and (classifier is None or regime==('bull' if side==1 else 'bear')):
                yield Intent(stamp+period,side,stop_points,target_points)
        history.append((h,l))

def candle_rows(path):
    with path.open(newline="") as f:
        reader=csv.reader(f)
        if next(reader,None)!=["timestamp_utc","open_x2","high_x2","low_x2","close_x2","tick_count"]:
            raise ValueError("invalid candle header")
        for t,*v in reader:
            if len(v)!=5:
                raise ValueError("invalid candle row")
            yield (millis(datetime.fromisoformat(t)),*map(int,v))

def run_many(warehouse,candles,configs,*,first=None):
    first=infer_month(warehouse,candles,first)
    guard_paths(warehouse,first,("manifest.json","ticks.parquet"))
    guard_paths(candles,first,("manifest.json","15_mid.csv"))
    w=json.loads((warehouse/"manifest.json").read_text())
    check_manifest_month(w,first)
    c=json.loads((candles/"manifest.json").read_text())
    check_manifest_month(c,first)
    import pyarrow.parquet as pq
    tickpath=warehouse/"ticks.parquet"
    barpath=candles/"15_mid.csv"
    if w["timezone"]!="UTC" or w["price_scale"]!=100000 or c["price_scale"]!=200000 or w["start"]!=c["start"] or w["end_inclusive"]!=c["end_inclusive"] or w["rows"]!=c["ticks"] or w["parquet_sha256"]!=c["source_sha256"] or sha(tickpath)!=w["parquet_sha256"] or sha(barpath)!=c["outputs"]["15_mid.csv"]:
        raise ValueError("input provenance mismatch")
    start=millis(datetime.fromisoformat(w["start"]).replace(tzinfo=timezone.utc))
    end=millis(datetime.fromisoformat(w["end_inclusive"]).replace(tzinfo=timezone.utc)+timedelta(days=1))
    pf=pq.ParquetFile(tickpath)
    if pf.metadata.num_rows!=w["rows"]:
        raise ValueError("tick count mismatch")
    count=0
    def ticks():
        nonlocal count
        for batch in pf.iter_batches(batch_size=65536,columns=["timestamp","bid_points","ask_points"]):
            for t,b,a in zip(*(batch.column(i).to_pylist() for i in range(3))):
                ms=millis(t)
                if not start<=ms<end:
                    raise ValueError("tick outside interval")
                count+=1
                yield Tick(ms,b,a)
    def bars():
        for row in candle_rows(barpath):
            if not start<=row[0]<end:
                raise ValueError("candle outside interval")
            yield row
    candidates={}
    for key,(lookback,stop_points,target_points,costs,regime_filter,direction) in configs.items():
        if direction not in (-1,0,1):
            raise ValueError('invalid direction')
        stream=signals(bars(),lookback,stop_points,target_points,regime_filter)
        candidates[key]=(restrict(stream,direction),costs)
    results=replay_many(ticks(),candidates)
    if count!=w["rows"] or sha(tickpath)!=w["parquet_sha256"] or sha(barpath)!=c["outputs"]["15_mid.csv"]:
        raise ValueError("input changed during replay")
    reports={}
    for key,result in results.items():
        lookback,stop_points,target_points,costs,regime_filter,direction=configs[key]
        result["trades"]=[asdict(t) for t in result["trades"]]
        reports[key]={"strategy":"m15_mid_breakout_regime_v1" if regime_filter else "m15_mid_breakout_v1","regime_filter":regime_filter,"direction":direction,"lookback":lookback,"stop_points":stop_points,"target_points":target_points,"costs":asdict(costs),"start":w["start"],"end_inclusive":w["end_inclusive"],"ticks":count,"tick_sha256":w["parquet_sha256"],"candle_sha256":c["outputs"]["15_mid.csv"],"calendar_reconciled":False,"research_accepted":False,"capital_accounting":False,"result":result}

    return reports

def restrict(stream,direction):
    yield from (i for i in stream if not direction or i.side==direction)

def run(warehouse,candles,lookback=20,stop_points=100,target_points=200,costs=Costs(),regime_filter=False,*,first=None):
    # Preserve the historical API for existing unnamed synthetic fixtures.
    # This branch cannot establish the dates of arbitrary unnamed paths before
    # reading the warehouse manifest. No production CLI uses it; do not treat
    # it as a sealed holdout boundary. New callers must provide first.
    wmonth,cmonth=path_month(warehouse),path_month(candles)
    if first is None and wmonth is None and cmonth is None:
        guard_legacy_unnamed(warehouse,("manifest.json","ticks.parquet"))
        guard_legacy_unnamed(candles,("manifest.json","15_mid.csv"))
        manifest=json.loads((warehouse/"manifest.json").read_text())
        first=development_month(date.fromisoformat(manifest["start"]))[0]
        check_manifest_month(manifest,first)
    return run_many(warehouse,candles,{"single":(lookback,stop_points,target_points,costs,regime_filter,0)},first=first)["single"]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--month",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--regime-filter",action="store_true")
    a=p.parse_args()
    try:
        first=parse_month(a.month)
        output=guard_new_report(a.output, first=first)
    except (ValueError, FileExistsError) as exc:
        p.error(str(exc))
    month=first.strftime("%Y/%m")
    result=run(Path("data/parquet/EURUSD")/month,Path("data/candles/EURUSD")/month,regime_filter=a.regime_filter,first=first)
    output=guard_new_report(output, first=first)
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("x") as f:
        json.dump(result,f,indent=2)
        f.write("\n")
    print(json.dumps({k:v for k,v in result["result"].items() if k!="trades"},indent=2))
if __name__=="__main__":
    main()

