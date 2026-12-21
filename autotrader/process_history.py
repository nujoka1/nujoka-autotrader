"""Bounded, resumable offline processing of published monthly partitions."""
import argparse
import json
import os
import shutil
import tempfile
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from time import monotonic
from .qdm_bulk import months
from .warehouse import convert,sha
from .candle_store import build, PERIODS
from .development_boundary import development_range, development_month, guard_paths, guard_root, guard_report
from .research_replay import run_many
from .experiments import configs,summary

from .processing_lock import lock


CANDLE_FILES = ("manifest.json", *(f"{n}_{side}.csv" for n in PERIODS
                                    for side in ("bid", "ask", "mid")))


def guard_processing_month(raw, warehouse, candles, output, first):
    development_month(first)
    key = first.strftime("%Y/%m")
    guard_paths(raw/key, first, ("manifest.json", "ticks.csv"))
    guard_paths(warehouse/key, first, ("manifest.json", "ticks.parquet"))
    guard_paths(candles/key, first, CANDLE_FILES)
    return guard_report(output, first)

def publish(path,report):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=".experiment-",dir=path.parent)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(report,f,indent=2,allow_nan=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.link(name,path)
    finally:
        os.unlink(name)

def process(start,end,raw,warehouse,candles,output,*,utc_confirmed=False,
            max_months=1,experiment=False,emit=print):
    if utc_confirmed is not True:
        raise ValueError("explicit UTC confirmation required")
    if type(max_months) is not int or not 1<=max_months<=120:
        raise ValueError("invalid month limit")
    development_range(start, end)
    intervals=list(months(start,end))
    roots=[guard_root(p) for p in (raw,warehouse,candles,output)]
    if any(a==b or a in b.parents or b in a.parents for i,a in enumerate(roots) for b in roots[i+1:]):
        raise ValueError("processing roots must be separate")
    raw,warehouse,candles,output=roots
    done=0
    lock_paths=(warehouse/".warehouse.lock",candles/".candle.lock",output/".processing.lock")
    for path in lock_paths:
        guard_root(path.parent, (path.name, path.name+".flock"))
    with ExitStack() as stack:
        for path in lock_paths:
            stack.enter_context(lock(path))
        for first,last in intervals:
            if done>=max_months:
                break
            key=first.strftime("%Y/%m")
            source,w,c=raw/key,warehouse/key,candles/key
            reportpath=guard_processing_month(raw, warehouse, candles, output, first)
            if not (source/"manifest.json").is_file():
                emit({"month":key,"status":"not_ready"})
                continue
            if shutil.disk_usage(warehouse).free<100*1024**3 or shutil.disk_usage(candles).free<100*1024**3 or shutil.disk_usage(output).free<100*1024**3:
                raise RuntimeError("disk reserve reached")
            t=monotonic()
            ws=convert(source,w,first,last,True)
            cs=build(w,c,first,last)
            reportpath=guard_processing_month(raw, warehouse, candles, output, first)
            wm=json.loads((w/"manifest.json").read_text())
            cm=json.loads((c/"manifest.json").read_text())
            if wm["rows"]!=cm["ticks"] or wm["parquet_sha256"]!=cm["source_sha256"]:
                raise ValueError("partition mismatch")
            # The immutable report binds artifacts and configuration version.
            evidence={"protocol":"processing_v1","month":key,"raw_sha256":wm["source_sha256"],
                      "tick_sha256":wm["parquet_sha256"],"candle_manifest_sha256":sha(c/"manifest.json"),
                      "ticks":wm["rows"],"calendar_reconciled":False,"research_accepted":False,
                      "experiment":experiment}
            if reportpath.exists():
                old=json.loads(reportpath.read_text())
                if old.get("evidence")!=evidence:
                    raise ValueError("existing report evidence mismatch")
                emit({"month":key,"status":"verified_existing"})
                continue
            report={"evidence":evidence}
            if experiment:
                result=run_many(w,c,configs())
                report.update(reports=result,summary={k:summary(v) for k,v in result.items()},
                              cash={"net_points":0,"drawdown_points":0})
            report["elapsed_seconds"]=round(monotonic()-t,3)
            publish(reportpath,report)
            done+=1
            emit({"month":key,"status":"published","warehouse":ws,"candles":cs,
                  "elapsed_seconds":report["elapsed_seconds"]})
    return done

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",type=date.fromisoformat,required=True)
    p.add_argument("--end",type=date.fromisoformat,required=True)
    p.add_argument("--max-months",type=int,default=1)
    p.add_argument("--confirm-utc",action="store_true")
    p.add_argument("--experiment",action="store_true")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    process(a.start,a.end,Path("data/raw/dukascopy/EURUSD"),Path("data/parquet/EURUSD"),
            Path("data/candles/EURUSD"),a.output,utc_confirmed=a.confirm_utc,
            max_months=a.max_months,experiment=a.experiment,
            emit=lambda x:print(json.dumps(x),flush=True))

if __name__=="__main__":
    main()
