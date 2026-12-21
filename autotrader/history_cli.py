"""Independent historical smoke experiment; no execution."""
import argparse
import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from .history import acquire,csv_bytes,import_csv
from .paper import benchmark
from .strategies import NAMES
from .development_boundary import parse_month, guard_month_file, guard_utc_interval, guard_root

def main():
    p=argparse.ArgumentParser()
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument("--start")
    source.add_argument("--csv",type=Path)
    p.add_argument("--hours",type=int,default=4)
    p.add_argument("--month",help="required YYYY-MM for --csv; CSV must be in YYYY/MM")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    try:
        output = guard_root(a.output)
        if a.csv is not None:
            first = parse_month(a.month)
            guard_month_file(a.csv, first)
        else:
            if a.month is not None or not 1 <= a.hours <= 24:
                raise ValueError("invalid hourly request")
            start = datetime.fromisoformat(a.start)
            if any((start.minute, start.second, start.microsecond)):
                raise ValueError("UTC hour required")
            guard_utc_interval(start, start+timedelta(hours=a.hours))
    except ValueError as exc:
        p.error(str(exc))
    if output.exists():
        p.error("existing report directory")
    if a.csv is not None:
        quotes,digest=import_csv(a.csv, first=first)
        sources=[{"kind":"user_supplied_csv","sha256":digest}]
    else:
        quotes,sources=acquire(start,a.hours)
    payload=csv_bytes(quotes)
    report={"status":"historical_smoke_only","symbol":"EURUSD","source":"user supplied CSV (provenance unverified)" if a.csv is not None else "Dukascopy legacy hourly endpoint","rows":len(quotes),"start":quotes[0].time.isoformat(),"end":quotes[-1].time.isoformat(),"csv_sha256":hashlib.sha256(payload).hexdigest(),"sources":sources,"results":{n:asdict(benchmark(quotes,n)) for n in NAMES}}
    output = guard_root(output)
    output.mkdir(parents=True,exist_ok=False)
    (output/"quotes.csv").write_bytes(payload)
    (output/"report.json").write_text(json.dumps(report,default=str,indent=2)+"\n")
    print(json.dumps(report,default=str,indent=2))

if __name__=="__main__":
    main()
