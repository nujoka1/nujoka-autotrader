"""Reproducible offline candle report from a local cTrader JSON export."""
import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from .volatility_screen import screen

def report(payload,start_ms,end_ms):
    if len(payload)>32*1024*1024:
        raise ValueError("input too large")
    obj=json.loads(payload)
    if obj.get("symbolId")!=1 or obj.get("period")!="M_15":
        raise ValueError("expected EURUSD symbol 1 M15 export")
    rows=obj["trendbars"]
    if not isinstance(rows,list) or len(rows)<24:
        raise ValueError("insufficient observations")
    results=screen(rows,start_ms,end_ms)
    return {"status":"offline_exploratory","sha256":hashlib.sha256(payload).hexdigest(),"rows":len(rows),"first_ms":rows[0]["timestamp"],"last_ms":rows[-1]["timestamp"],"requested_start_ms":start_ms,"requested_end_ms":end_ms,"results":[asdict(x) for x in results]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("--start-ms",type=int,required=True)
    p.add_argument("--end-ms",type=int,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    with a.input.open("rb") as f:
        payload=f.read(32*1024*1024+1)
    result=report(payload,a.start_ms,a.end_ms)
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
        f.write("\n")
if __name__=="__main__":
    main()
