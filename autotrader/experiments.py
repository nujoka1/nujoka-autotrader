"""Registered offline experiments, one shared tick pass per month."""
import argparse
import json
from pathlib import Path
from datetime import date
from dataclasses import replace
from .qdm_bulk import months
from .research_replay import run_many
from .tick_execution import Costs

def configs():
    c=Costs()
    return {"EXP-001":(20,100,200,c,False,0),
            "EXP-002":(20,100,200,c,True,0),
            "EXP-003":(20,100,200,c,False,1),
            "EXP-004":(20,100,200,c,False,-1),
            "EXP-002-STRESS":(20,100,200,replace(c,commission_points=c.commission_points+10),True,0)}

def summary(report):
    r=report["result"]
    net=[t["net_points"] for t in r["trades"]]
    wins=sum(x for x in net if x>0)
    losses=-sum(x for x in net if x<0)
    return {"trades":len(net),"wins":sum(x>0 for x in net),"net_points":sum(net),
            "marked_points":r["marked_points"],"profit_factor":wins/losses if losses else None,
            "expectancy_points":sum(net)/len(net) if net else None,
            "drawdown_points":r["max_marked_drawdown_points"],
            "open_position":r["open_position"],
            "extra_cost_fixed_trades":{str(p):sum(net)-p*len(net) for p in (2,5,10,20)}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",type=date.fromisoformat,required=True)
    p.add_argument("--end",type=date.fromisoformat,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if not date(2016,12,1)<=a.start<a.end<=date(2025,1,1):
        p.error("development data only")
    a.output.mkdir(parents=True,exist_ok=True)
    for start,_ in months(a.start,a.end):
        key=start.strftime("%Y/%m")
        dest=a.output/(start.strftime("%Y-%m")+".json")
        if dest.exists():
            raise ValueError("existing report; choose nonoverlapping range or new output")
        result=run_many(Path("data/parquet/EURUSD")/key,Path("data/candles/EURUSD")/key,configs())
        report={"month":key,"protocol":"experiment_v1","research_accepted":False,
                "cash":{"net_points":0,"drawdown_points":0},
                "reports":result,"summary":{k:summary(v) for k,v in result.items()}}
        tmp=dest.with_suffix(".json.part")
        with tmp.open("x") as f:
            json.dump(report,f,indent=2,allow_nan=False)
            f.write("\n")
        # Exclusive publication; never overwrite previous experiment evidence.
        import os
        os.link(tmp,dest)
        tmp.unlink()
        print(key,json.dumps(report["summary"]),flush=True)
if __name__=="__main__":
    main()
