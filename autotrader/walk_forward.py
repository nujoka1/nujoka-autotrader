"""Chronological monthly-reset research comparison. No live execution."""
import argparse
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from .qdm_bulk import months
from .research_replay import run
from .tick_execution import Costs
from .development_boundary import development_range, parse_month, guard_root, guard_paths, guard_new_report

CANDIDATES=("cash","baseline","regime")
START=date(2016,12,1)
END=date(2025,1,1)
HOLDOUT_START=END
HOLDOUT_END=date(2026,9,1)
# September-November 2026 already used in exploratory research.

def keys(start,end):
    development_range(start,end)
    return [a.strftime("%Y/%m") for a,_ in months(start,end)]

def folds(sequence,train=24,test=6):
    if type(train) is not int or type(test) is not int or min(train,test)<1:
        raise ValueError("invalid window")
    if len(set(sequence))!=len(sequence) or list(sequence)!=sorted(sequence):
        raise ValueError("invalid chronology")
    for i in range(train,len(sequence)-test+1,test):
        yield sequence[i-train:i],sequence[i:i+test]

def summarize(results):
    if not results:
        raise ValueError("no months")
    return {"months":len(results),"marked_points":sum(x["marked_points"] for x in results),"realized_points":sum(x["realized_points"] for x in results),"closed_trades":sum(len(x["trades"]) for x in results),"worst_month_drawdown_points":max(x["max_marked_drawdown_points"] for x in results),"open_month_ends":sum(bool(x["open_position"]) for x in results)}

def choose(training):
    if set(training)!=set(CANDIDATES):
        raise ValueError("missing candidate")
    scores={k:summarize(v)["marked_points"] for k,v in training.items()}
    # Tie goes to cash, then simpler baseline.
    return max(CANDIDATES,key=lambda k:scores[k]),scores

def cash():
    return {"marked_points":0,"realized_points":0,"trades":[],"max_marked_drawdown_points":0,"open_position":False}

def admit_inputs(warehouse, candles, sequence, *, require_files=True):
    # Validate the entire chronology before statting or opening any artifacts.
    if sequence != keys(START,END)[:len(sequence)]:
        raise ValueError("development range must be contiguous from start")
    warehouse, candles = guard_root(warehouse), guard_root(candles)
    for k in sequence:
        first = parse_month(k.replace("/", "-"))
        guard_paths(warehouse/k, first, ("manifest.json", "ticks.parquet"))
        guard_paths(candles/k, first, ("manifest.json", "15_mid.csv"))
        if require_files and not all(path.is_file() for path in (
                warehouse/k/"manifest.json", warehouse/k/"ticks.parquet",
                candles/k/"manifest.json", candles/k/"15_mid.csv")):
            raise ValueError("missing completed partition "+k)
    return warehouse, candles


def evaluate(warehouse,candles,sequence,train=24,test=6,costs=Costs(),runner=run):
    windows=list(folds(sequence,train,test))
    if not windows:
        raise ValueError("insufficient development months")
    # The built-in disk runner requires every artifact. Explicit alternate
    # runners may implement an in-memory source, but still undergo path admission.
    warehouse, candles = admit_inputs(warehouse, candles, sequence, require_files=runner is run)
    cache={}
    provenance={}
    def result(k,candidate):
        if candidate=="cash":
            return cash()
        key=(k,candidate)
        if key not in cache:
            first = parse_month(k.replace("/", "-"))
            guard_paths(warehouse/k, first, ("manifest.json", "ticks.parquet"))
            guard_paths(candles/k, first, ("manifest.json", "15_mid.csv"))
            report=runner(warehouse/k,candles/k,costs=costs,regime_filter=candidate=="regime")
            if report["start"]!=first.isoformat() or report["costs"]!=asdict(costs):
                raise ValueError("replay provenance mismatch")
            fingerprint=(report["tick_sha256"],report["candle_sha256"])
            if k in provenance and provenance[k]!=fingerprint:
                raise ValueError("candidate inputs differ")
            provenance[k]=fingerprint
            cache[key]=report["result"]
        return cache[key]
    records=[]
    selected_results=[]
    for training,testing in windows:
        # Candidate scoring sees only earlier months.
        candidate,scores=choose({c:[result(k,c) for k in training] for c in CANDIDATES})
        selected=[result(k,candidate) for k in testing]
        selected_results.extend(selected)
        records.append({"train":training,"test":testing,"selected":candidate,"training_scores":scores,"test_summary":summarize(selected)})
    return {"protocol":"monthly_reset_v1","costs":asdict(costs),"candidates":list(CANDIDATES),"folds":records,"out_of_sample":summarize(selected_results),"provenance":provenance,"holdout":{"start":str(HOLDOUT_START),"end_exclusive":str(HOLDOUT_END),"executed":False,"untouched_status":"not established"},"research_accepted":False,"calendar_reconciled":False,"capital_accounting":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--end",type=date.fromisoformat,default=END)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    try:
        seq=keys(START,a.end)
        output=guard_new_report(a.output)
        w,c=admit_inputs(Path("data/parquet/EURUSD"),Path("data/candles/EURUSD"),seq)
    except (ValueError, FileExistsError) as exc:
        p.error(str(exc))
    report=evaluate(w,c,seq)
    output=guard_new_report(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("x") as f:
        json.dump(report,f,indent=2)
        f.write("\n")
if __name__=="__main__":
    main()
