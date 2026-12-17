"""Independent, resumable hourly Dukascopy EURUSD archive. No trading."""
import argparse
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from .history import decode_hour, fetch_hour, MAX_COMPRESSED

HOUR=timedelta(hours=1)

def utc_hour(value):
    dt=datetime.fromisoformat(value)
    if dt.tzinfo is None or dt.utcoffset()!=timedelta(0) or dt.minute or dt.second or dt.microsecond:
        raise ValueError("UTC hour boundary required")
    return dt.astimezone(timezone.utc)

def hours(start,end):
    if start>=end or end-start>timedelta(days=3660):
        raise ValueError("invalid archive range")
    while start<end:
        yield start
        start+=HOUR

def atomic(path,payload):
    tmp=path.with_suffix(path.suffix+".part")
    with tmp.open("wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,path)

def inspect(blob,hour):
    count=0
    first=last=None
    for quote in decode_hour(blob,hour):
        if first is None:
            first=quote.time.isoformat()
        last=quote.time.isoformat()
        count+=1
    return {"hour":hour.isoformat(),"sha256":hashlib.sha256(blob).hexdigest(),"bytes":len(blob),"ticks":count,"first":first,"last":last}

def archive_hour(root,hour,fetch=fetch_hour):
    folder=root/"EURUSD"/hour.strftime("%Y/%m/%d")
    folder.mkdir(parents=True,exist_ok=True)
    raw=folder/(hour.strftime("%H")+".bi5")
    meta=raw.with_suffix(".json")
    if raw.exists():
        with raw.open("rb") as f:
            blob=f.read(MAX_COMPRESSED+1)
        actual=inspect(blob,hour)
        if meta.exists():
            recorded=json.loads(meta.read_text())
            if any(recorded.get(k)!=v for k,v in actual.items()):
                raise ValueError("archive integrity mismatch")
            return "reused",actual
        # A crash between writes may leave an unverified raw file.
        # Recover only by fetching again and comparing exact bytes.
        url,new=fetch(hour)
        if new!=blob:
            raise ValueError("orphan archive differs from provider")
        atomic(meta,json.dumps(dict(actual,url=url),sort_keys=True).encode())
        return "recovered",actual
    if meta.exists():
        raise ValueError("metadata exists without raw archive")
    url,blob=fetch(hour)
    actual=inspect(blob,hour)
    atomic(raw,blob)
    atomic(meta,json.dumps(dict(actual,url=url),sort_keys=True).encode())
    return "downloaded",actual

def run(root,start,end,delay=1.0,fetch=fetch_hour):
    if not 1<=delay<=60:
        raise ValueError("request delay must be 1 to 60 seconds")
    totals={"downloaded":0,"reused":0,"recovered":0,"unresolved":0,"ticks":0}
    root.mkdir(parents=True,exist_ok=True)
    # Exclusive local writer; never remove an existing lock automatically.
    lock=root/".archive.lock"
    with lock.open("x") as f:
        f.write(str(os.getpid()))
    try:
        with (root/"attempts.jsonl").open("a",encoding="utf-8") as log:
            for hour in hours(start,end):
                try:
                    status,meta=archive_hour(root,hour,fetch)
                except HTTPError as exc:
                    if exc.code!=404:
                        raise
                    status,meta="unresolved",{"hour":hour.isoformat(),"ticks":0,"reason":"HTTP 404; closure or missing data not classified"}
                totals[status]+=1
                totals["ticks"]+=meta["ticks"]
                log.write(json.dumps(dict(meta,status=status),sort_keys=True)+"\n")
                log.flush()
                if status!="reused":
                    time.sleep(delay)
    finally:
        lock.unlink()
    return totals

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",required=True,type=utc_hour)
    p.add_argument("--end",required=True,type=utc_hour)
    p.add_argument("--root",type=Path,default=Path("data/tick_archive"))
    p.add_argument("--delay",type=float,default=1.0)
    a=p.parse_args()
    totals=run(a.root,a.start,a.end,a.delay)
    print(json.dumps(totals,sort_keys=True))
    return int(totals["unresolved"]>0)

if __name__=="__main__":
    raise SystemExit(main())
