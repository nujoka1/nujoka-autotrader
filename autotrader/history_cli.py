"""Independent historical smoke experiment; no execution."""
import argparse
import hashlib
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from .history import acquire,csv_bytes
from .paper import benchmark
from .strategies import NAMES

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--start",required=True)
    p.add_argument("--hours",type=int,default=4)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    start=datetime.fromisoformat(a.start)
    quotes,sources=acquire(start,a.hours)
    payload=csv_bytes(quotes)
    report={"status":"historical_smoke_only","symbol":"EURUSD","source":"Dukascopy legacy hourly endpoint","rows":len(quotes),"start":quotes[0].time.isoformat(),"end":quotes[-1].time.isoformat(),"csv_sha256":hashlib.sha256(payload).hexdigest(),"sources":sources,"results":{n:asdict(benchmark(quotes,n)) for n in NAMES}}
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"quotes.csv").write_bytes(payload)
    (a.output/"report.json").write_text(json.dumps(report,default=str,indent=2)+"\n")
    print(json.dumps(report,default=str,indent=2))

if __name__=="__main__":
    main()
