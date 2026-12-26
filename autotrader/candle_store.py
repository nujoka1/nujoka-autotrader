"""Derive monthly UTC bid/ask/mid candles from verified Parquet snapshots."""
import argparse
import csv
import json
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from .warehouse import sha, validate_warehouse_manifest, check_parquet, iter_parquet_rows
from .price_units import DOUBLED_SCALE, quote_x2
from .development_boundary import development_month, guard_paths, require_named_partitions
from .processing_lock import lock as processing_lock
from .qdm_bulk import months

PERIODS=(1,5,15,30,60,240,1440)
EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)
SIDES=("bid","ask","mid")
CANDLE_HEADER=["timestamp_utc","open_x2","high_x2","low_x2","close_x2","tick_count"]

def derive(rows,emit):
    """One pass, exact doubled-point prices (midpoint need not be rounded)."""
    state={}
    previous=None
    count=0
    observed=set()
    for t,b,a in rows:
        if not isinstance(t,datetime) or t.utcoffset()!=timedelta(0) or t.microsecond%1000:
            raise ValueError("invalid UTC tick")
        if previous is not None and t<previous:
            raise ValueError("reversed ticks")
        previous=t
        delta=t-EPOCH
        minute=delta.days*1440+delta.seconds//60
        observed.add(minute)
        count+=1
        prices=quote_x2(b,a)
        for period in PERIODS:
            bucket=minute//period*period
            for side,p in zip(SIDES,prices):
                key=(period,side)
                old=state.get(key)
                if old is None or old[0]!=bucket:
                    if old is not None:
                        emit(key,old)
                    state[key]=[bucket,p,p,p,p,1]
                else:
                    old[2]=max(old[2],p)
                    old[3]=min(old[3],p)
                    old[4]=p
                    old[5]+=1
    for key,old in state.items():
        emit(key,old)
    return count,observed

def derive_fast(rows,emit):
    """Aggregate ticks once at M1, then merge exact OHLC into larger periods.

    Midpoint extrema are computed on each tick, never from bid/ask extrema.
    Equal timestamps retain source order; missing minutes remain missing.
    """
    previous=None
    minute=None
    current=None
    count=0
    observed=set()
    higher={}
    sides=SIDES

    def flush():
        observed.add(minute)
        for side,bar in zip(sides,current):
            emit((1,side),bar)
            for period in PERIODS[1:]:
                key=(period,side)
                bucket=minute//period*period
                old=higher.get(key)
                if old is None or old[0]!=bucket:
                    if old is not None:
                        emit(key,old)
                    higher[key]=[bucket,*bar[1:]]
                else:
                    old[2]=max(old[2],bar[2])
                    old[3]=min(old[3],bar[3])
                    old[4]=bar[4]
                    old[5]+=bar[5]

    for t,b,a in rows:
        if not isinstance(t,datetime) or t.utcoffset()!=timedelta(0) or t.microsecond%1000:
            raise ValueError("invalid UTC tick")
        if previous is not None and t<previous:
            raise ValueError("reversed ticks")
        previous=t
        delta=t-EPOCH
        m=delta.days*1440+delta.seconds//60
        prices=quote_x2(b,a)
        count+=1
        if m!=minute:
            if current is not None:
                flush()
            minute=m
            current=[[m,p,p,p,p,1] for p in prices]
        else:
            for bar,p in zip(current,prices):
                bar[2]=max(bar[2],p)
                bar[3]=min(bar[3],p)
                bar[4]=p
                bar[5]+=1
    if current is not None:
        flush()
    for key,bar in higher.items():
        emit(key,bar)
    return count,observed

def coverage(observed,start,stop):
    """Diagnostic only; no inferred holiday or weekend certification."""
    first=(datetime.combine(start,datetime.min.time(),timezone.utc)-EPOCH).days*1440
    last=first+((stop-start).days+1)*1440
    if any(not first<=m<last for m in observed):
        raise ValueError("tick outside monthly boundary")
    gaps=[]
    begin=None
    for m in range(first,last):
        if m not in observed:
            if begin is None:
                begin=m
        elif begin is not None:
            gaps.append([begin,m])
            begin=None
    if begin is not None:
        gaps.append([begin,last])
    return {"calendar_minutes":last-first,"observed_minutes":len(observed),"unobserved_minutes":last-first-len(observed),"unclassified_gaps_epoch_minutes":gaps,"calendar_reconciled":False}

def validate_candle_manifest(m,warehouse_manifest,start,stop):
    development_month(start,stop)
    import re
    if (m.get("start")!=str(start) or m.get("end_inclusive")!=str(stop)
            or m.get("source_sha256")!=warehouse_manifest["parquet_sha256"]
            or type(m.get("ticks")) is not int or m["ticks"]!=warehouse_manifest["rows"]
            or type(m.get("price_scale")) is not int or m["price_scale"]!=DOUBLED_SCALE
            or m.get("research_accepted") is not False or m.get("calendar_reconciled") is not False
            or type(m.get("outputs")) is not dict
            or set(m["outputs"])!={f"{n}_{side}.csv" for n in PERIODS for side in SIDES}
            or any(type(v) is not str or re.fullmatch(r"[0-9a-f]{64}",v) is None
                   for v in m["outputs"].values())):
        raise ValueError("existing candle partition mismatch")
    return m


def build(source,dest,start,stop):
    development_month(start, stop)
    require_named_partitions(start, source, dest)
    guard_paths(source, start, ("manifest.json", "ticks.parquet"))
    guard_paths(dest, start, ("manifest.json", *(f"{n}_{side}.csv" for n in PERIODS
                                                 for side in ("bid", "ask", "mid"))))
    import pyarrow.parquet as pq
    m=json.loads((source/"manifest.json").read_text())
    p=source/"ticks.parquet"
    validate_warehouse_manifest(m,start,stop)
    old=None
    if dest.exists():
        old=json.loads((dest/"manifest.json").read_text())
        validate_candle_manifest(old,m,start,stop)
    if sha(p)!=m["parquet_sha256"]:
        raise ValueError("source provenance mismatch")
    pf=pq.ParquetFile(p)
    check_parquet(pf,m["rows"])
    if old is not None:
        if any(sha(dest/name)!=digest for name,digest in old["outputs"].items()):
            raise ValueError("existing candle partition mismatch")
        return "reused"
    dest.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix=".candles-",dir=dest.parent))
    from contextlib import ExitStack
    import shutil
    try:
        with ExitStack() as stack:
            writers={}
            totals={}
            for n in PERIODS:
                for side in ("bid","ask","mid"):
                    key=(n,side)
                    f=stack.enter_context((stage/f"{n}_{side}.csv").open("w",newline=""))
                    writers[key]=csv.writer(f)
                    writers[key].writerow(CANDLE_HEADER)
                    totals[key]=0
            def emit(key,row):
                writers[key].writerow([(EPOCH+timedelta(minutes=row[0])).isoformat(),*row[1:]])
                totals[key]+=row[5]
            def rows():
                for t,b,a,_ in iter_parquet_rows(pf,start,stop,m["rows"]):
                    yield t,b,a
            n,observed=derive_fast(rows(),emit)
        if not n or n!=m["rows"] or any(v!=n for v in totals.values()) or sha(p)!=m["parquet_sha256"]:
            raise ValueError("candle count reconciliation failed")
        report=coverage(observed,start,stop)
        report.update(source_sha256=m["parquet_sha256"],start=str(start),end_inclusive=str(stop),ticks=n,price_scale=DOUBLED_SCALE,outputs={f.name:sha(f) for f in stage.glob("*.csv")},research_accepted=False)
        (stage/"manifest.json").write_text(json.dumps(report,indent=2)+"\n")
        os.rename(stage,dest)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return "derived_unreconciled"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=Path("data/parquet/EURUSD"))
    p.add_argument("--dest",type=Path,default=Path("data/candles/EURUSD"))
    p.add_argument("--start",type=date.fromisoformat,default=date(2016,12,1))
    p.add_argument("--end",type=date.fromisoformat,default=date(2025,1,1))
    a=p.parse_args()
    if not date(2016,12,1)<=a.start<a.end<=date(2025,1,1):
        p.error("outside development period")
    list(months(a.start,a.end))
    a.dest.mkdir(parents=True,exist_ok=True)
    lock=a.dest/".candle.lock"
    with processing_lock(lock):
        for start,stop in months(a.start,a.end):
            key=start.strftime("%Y/%m")
            if not (a.source/key/"manifest.json").is_file():
                print(key,"not_ready",flush=True)
                continue
            print(key,build(a.source/key,a.dest/key,start,stop),flush=True)
if __name__=="__main__":
    main()
