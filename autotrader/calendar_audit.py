"""Read-only monthly coverage diagnostics, not market-calendar certification."""
import argparse
import json
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from .qdm_bulk import months,validate
from .warehouse import sha
from .development_boundary import development_month, guard_paths, require_named_partitions
from .candle_store import EPOCH,coverage
from .research_replay import millis
from .process_history import publish

def classify(observed,first,last):
    report=coverage(observed,first,last)
    counts={"weekend_core":0,"weekday_or_boundary":0}
    intervals=[]
    for start,end in report["unclassified_gaps_epoch_minutes"]:
        for minute in range(start,end):
            t=EPOCH+timedelta(minutes=minute)
            # Saturday only: deliberately conservative diagnostic classification.
            kind="weekend_core" if t.weekday()==5 else "weekday_or_boundary"
            counts[kind]+=1
            if intervals and intervals[-1]["kind"]==kind and intervals[-1]["end"]==minute:
                intervals[-1]["end"]=minute+1
            else:
                intervals.append({"start":minute,"end":minute+1,"kind":kind})
    return {"observed_minutes":report["observed_minutes"],"calendar_minutes":report["calendar_minutes"],
            "missing_minutes":report["unobserved_minutes"],"gap_counts":counts,"intervals":intervals,
            "calendar_reconciled":False}

def audit_month(raw,warehouse,first,last):
    development_month(first, last)
    require_named_partitions(first, raw, warehouse)
    guard_paths(raw, first, ("manifest.json", "ticks.csv"))
    guard_paths(warehouse, first, ("manifest.json", "ticks.parquet"))
    import pyarrow.parquet as pq
    source=raw/"ticks.csv"
    rm=json.loads((raw/"manifest.json").read_text())
    wm=json.loads((warehouse/"manifest.json").read_text())
    p=warehouse/"ticks.parquet"
    for m in (rm,wm):
        if m["start"]!=str(first) or m["end_inclusive"]!=str(last):
            raise ValueError("interval mismatch")
    v=validate(source,first,last)
    if v!=rm["validation"] or wm["source_sha256"]!=v["sha256"] or wm["rows"]!=v["ticks"] or wm["timezone"]!="UTC" or wm["price_scale"]!=100000 or sha(p)!=wm["parquet_sha256"]:
        raise ValueError("source or warehouse mismatch")
    start=millis(datetime.combine(first,datetime.min.time(),timezone.utc))
    end=millis(datetime.combine(last+timedelta(days=1),datetime.min.time(),timezone.utc))
    observed=set()
    previous=None
    n=0
    max_gap=0
    equal=0
    spreads={"zero":0,"over_3_pips":0,"maximum_points":0}
    from .warehouse import batches
    # Exact row-level comparison to original CSV, independent of candle outputs.
    original=(row for batch in batches(source) for row in batch)
    for batch in pq.ParquetFile(p).iter_batches(batch_size=65536,columns=["timestamp","bid_points","ask_points","source_volume"]):
        for t,b,a,vol in zip(*(batch.column(i).to_pylist() for i in range(4))):
            expected=next(original,None)
            if expected!=(t,b,a,vol):
                raise ValueError("row-level mismatch")
            ms=millis(t)
            if not start<=ms<end or type(b) is not int or type(a) is not int or not 0<b<=a or previous is not None and ms<previous:
                raise ValueError("invalid warehouse tick")
            if previous is not None:
                max_gap=max(max_gap,ms-previous)
                equal+=int(ms==previous)
            previous=ms
            observed.add(ms//60000)
            spread=a-b
            spreads["zero"]+=int(spread==0)
            spreads["over_3_pips"]+=int(spread>30)
            spreads["maximum_points"]=max(spreads["maximum_points"],spread)
            n+=1
    if next(original,None) is not None or n!=v["ticks"] or equal!=v["same_timestamp_rows"] or max_gap!=v["max_gap_ms"] or sha(source)!=v["sha256"] or sha(p)!=wm["parquet_sha256"]:
        raise ValueError("final integrity mismatch")
    return {"protocol":"coverage_v1","start":str(first),"end_inclusive":str(last),
            "raw_sha256":v["sha256"],"tick_sha256":wm["parquet_sha256"],"ticks":n,
            "row_parity":True,"max_gap_ms":max_gap,"same_timestamp_rows":equal,"spreads":spreads,
            "coverage":classify(observed,first,last),"source_count_independently_verified":False,
            "calendar_reconciled":False,"research_accepted":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",type=date.fromisoformat,required=True)
    p.add_argument("--end",type=date.fromisoformat,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if not date(2016,12,1)<=a.start<a.end<=date(2025,1,1):
        p.error("outside development period")
    for first,last in months(a.start,a.end):
        key=first.strftime("%Y/%m")
        raw=Path("data/raw/dukascopy/EURUSD")/key
        w=Path("data/parquet/EURUSD")/key
        if not (raw/"manifest.json").is_file() or not (w/"manifest.json").is_file():
            print(key,"not_ready",flush=True)
            continue
        path=a.output/(first.strftime("%Y-%m")+".json")
        if path.exists():
            raise ValueError("existing audit report")
        result=audit_month(raw,w,first,last)
        publish(path,result)
        print(key,json.dumps({k:v for k,v in result["coverage"].items() if k!="intervals"}),flush=True)
if __name__=="__main__":
    main()
