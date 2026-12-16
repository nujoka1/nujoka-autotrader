"""Independent historical smoke experiment; no execution."""
import argparse
import hashlib
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from .history import acquire,csv_bytes,import_csv
from .paper import benchmark
from .strategies import NAMES

def main():
    p=argparse.ArgumentParser()
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument("--start")
    source.add_argument("--csv",type=Path)
    p.add_argument("--hours",type=int,default=4)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if a.csv is not None:
        quotes,digest=import_csv(a.csv)
        sources=[{"kind":"user_supplied_csv","sha256":digest}]
    else:
        quotes,sources=acquire(datetime.fromisoformat(a.start),a.hours)
    payload=csv_bytes(quotes)
    report={"status":"historical_smoke_only","symbol":"EURUSD","source":"user supplied CSV (provenance unverified)" if a.csv is not None else "Dukascopy legacy hourly endpoint","rows":len(quotes),"start":quotes[0].time.isoformat(),"end":quotes[-1].time.isoformat(),"csv_sha256":hashlib.sha256(payload).hexdigest(),"sources":sources,"results":{n:asdict(benchmark(quotes,n)) for n in NAMES}}
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"quotes.csv").write_bytes(payload)
    (a.output/"report.json").write_text(json.dumps(report,default=str,indent=2)+"\n")
    print(json.dumps(report,default=str,indent=2))

if __name__=="__main__":
    main()
