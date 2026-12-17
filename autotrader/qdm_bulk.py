"""Independent local QDM monthly acquisition; no broker orders."""
import argparse
import calendar
import csv
import hashlib
import json
import os
import shutil
import subprocess
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

HEADER=["DateTime","Bid","Ask","Volume"]
DEFAULT_ROOT=Path("data/raw/dukascopy/EURUSD")

def months(start,end):
    if start.day!=1 or end.day!=1 or not start<end:
        raise ValueError("month-aligned half-open range required")
    while start<end:
        stop=date(start.year,start.month,calendar.monthrange(start.year,start.month)[1])
        yield start,stop
        start=stop+timedelta(days=1)

def validate(path,start,stop):
    digest=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            digest.update(chunk)
    count=duplicates=0
    first=previous=None
    max_gap_ms=0
    days=set()
    with path.open("r",encoding="utf-8-sig",newline="") as f:
        reader=csv.reader(f)
        if next(reader,None)!=HEADER:
            raise ValueError("unexpected QDM CSV header")
        for row in reader:
            if len(row)!=4:
                raise ValueError("invalid column count")
            stamp=datetime.strptime(row[0],"%Y%m%d %H:%M:%S.%f")
            if not start<=stamp.date()<=stop or stamp.microsecond%1000:
                raise ValueError("timestamp outside bounds or precision")
            bid,ask,volume=map(Decimal,row[1:])
            if not all(x.is_finite() for x in (bid,ask,volume)) or not 0<bid<=ask or volume<0:
                raise ValueError("invalid price/spread/volume")
            if previous is not None:
                if stamp<previous:
                    raise ValueError("reversed timestamps")
                duplicates+=int(stamp==previous)
                max_gap_ms=max(max_gap_ms,(stamp-previous)//timedelta(milliseconds=1))
            if first is None:
                first=stamp
            previous=stamp
            days.add(stamp.date().isoformat())
            count+=1
    if not count:
        raise ValueError("empty dataset")
    return dict(sha256=digest.hexdigest(),bytes=path.stat().st_size,ticks=count,first=first.isoformat(),last=previous.isoformat(),same_timestamp_rows=duplicates,max_gap_ms=max_gap_ms,observed_dates=sorted(days),timezone="unconfirmed",calendar_reconciled=False)

def invoke(qdm,args,log):
    with log.open("ab") as f:
        result=subprocess.run([str(qdm),*args],cwd=qdm.parent,stdout=f,stderr=subprocess.STDOUT,check=False)
    if result.returncode:
        raise RuntimeError("QDM failed; inspect "+str(log))

def acquire(qdm,root,start,stop,reserve_gib=100):
    folder=root/start.strftime("%Y/%m")
    folder.mkdir(parents=True,exist_ok=True)
    final=folder/"ticks.csv"
    manifest=folder/"manifest.json"
    if final.exists() or manifest.exists():
        if not final.exists() or not manifest.exists() or validate(final,start,stop)!=json.loads(manifest.read_text())["validation"]:
            raise ValueError("incomplete or changed partition: "+str(folder))
        return "reused"
    if shutil.disk_usage(root).free<reserve_gib*1024**3:
        raise RuntimeError("disk reserve reached")
    stage=folder/"staging"
    stage.mkdir(exist_ok=False)
    args=["symbols=EURUSD","datefrom="+start.strftime("%Y.%m.%d"),"dateto="+stop.strftime("%Y.%m.%d")]
    log=folder/"qdm.log"
    invoke(qdm,["-data","action=update",*args,"overwrite=false"],log)
    invoke(qdm,["-data","action=export",*args,"timeframe=TICK","format=Generic tick format (comma delimited)","outputdir="+str(stage.resolve())],log)
    candidates=list(stage.glob("*.csv"))
    if len(candidates)!=1:
        raise ValueError("expected exactly one exported CSV")
    info=validate(candidates[0],start,stop)
    # A nonempty export is not proof of full monthly coverage.
    # Keep structural validation separate from calendar completeness.
    tmp=folder/"manifest.json.part"
    tmp.write_text(json.dumps(dict(start=str(start),end_inclusive=str(stop),validation=info),indent=2)+"\n")
    os.replace(candidates[0],final)
    os.replace(tmp,manifest)
    stage.rmdir()
    return "structural_only"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--qdm",type=Path,default=Path.home()/"Applications/AutoTrader-QDM/qdmcli")
    p.add_argument("--root",type=Path,default=DEFAULT_ROOT)
    p.add_argument("--start",type=date.fromisoformat,default=date(2016,12,1))
    p.add_argument("--end",type=date.fromisoformat,default=date(2026,12,1))
    p.add_argument("--pilot",type=Path)
    a=p.parse_args()
    if a.pilot:
        print(json.dumps(validate(a.pilot,date(2016,12,1),date(2016,12,8)),indent=2))
        return
    qdm=a.qdm.resolve(strict=True)
    root=a.root.resolve()
    root.mkdir(parents=True,exist_ok=True)
    lock=root/".qdm-bulk.lock"
    with lock.open("x") as f:
        f.write(str(os.getpid()))
    try:
        for start,stop in months(a.start,a.end):
            print(start,acquire(qdm,root,start,stop),flush=True)
    finally:
        lock.unlink()

if __name__=="__main__":
    main()
