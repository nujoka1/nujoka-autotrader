"""Continuous local historical processing; no broker or QDM control."""
import argparse
import json
import os
import signal
import tempfile
import threading
from datetime import date,datetime,timezone
from pathlib import Path
from .process_history import process,lock
from .qdm_bulk import months
from .service_watchdog import Watchdog
from .incremental_scheduler import Scheduler
from .development_boundary import guard_root

def heartbeat(path,state,**details):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=".heartbeat-",dir=path.parent)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump({"state":state,"pid":os.getpid(),
                       "updated_utc":datetime.now(timezone.utc).isoformat(),**details},f,allow_nan=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def serve(work,stop,status,*,poll=60,max_backoff=900,max_failures=5):
    """One bounded batch at a time; fatal integrity errors stop, not retry."""
    if any(type(x) is not int for x in (poll,max_backoff,max_failures)) or not 1<=poll<=3600 or not poll<=max_backoff<=3600 or not 1<=max_failures<=20:
        raise ValueError("invalid supervision limits")
    failures=0
    completed=0
    try:
        while not stop.is_set():
            status("processing",completed=completed,failures=failures)
            try:
                count=work(lambda event:status("processing",completed=completed,failures=failures,last_event=event))
                if type(count) is not int or count<0:
                    raise ValueError("invalid worker result")
            except (BlockingIOError,FileExistsError) as exc:
                failures+=1
                if failures>=max_failures:
                    status("blocked",completed=completed,failures=failures,error=type(exc).__name__)
                    return 2
                delay=min(max_backoff,poll*2**(failures-1))
                status("backoff",completed=completed,failures=failures,retry_seconds=delay,error=type(exc).__name__)
                stop.wait(delay)
                continue
            except Exception as exc:
                status("failed",completed=completed,error=type(exc).__name__)
                raise
            failures=0
            completed+=count
            status("idle",completed=completed,failures=0)
            if not count:
                stop.wait(poll)
        status("stopped",completed=completed,failures=failures)
        return 0
    except KeyboardInterrupt:
        status("interrupted",completed=completed)
        return 130

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start",type=date.fromisoformat,default=date(2016,12,1))
    p.add_argument("--end",type=date.fromisoformat,default=date(2025,1,1))
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--confirm-utc",action="store_true")
    p.add_argument("--experiment",action="store_true")
    p.add_argument("--poll",type=int,default=60)
    a=p.parse_args()
    if not a.confirm_utc:
        p.error("explicit UTC provenance confirmation required")
    list(months(a.start,a.end))
    if not date(2016,12,1)<=a.start<a.end<=date(2025,1,1):
        p.error("invalid processing range")
    a.output=guard_root(a.output, (".history-service.lock", ".history-service.lock.flock",
                                   "service-liveness.json", "service-health.json"))
    stop=threading.Event()
    for sig in (signal.SIGTERM,signal.SIGINT):
        signal.signal(sig,lambda *_:stop.set())
    watchdog=Watchdog(a.output/"service-liveness.json")
    def status(state,**details):
        watchdog.progress(state)
        heartbeat(a.output/"service-health.json",state,**details)
        print(json.dumps({"state":state,**details}),flush=True)
    with lock(a.output/".history-service.lock"):
        scheduler=Scheduler(a.start,a.end,Path("data/raw/dukascopy/EURUSD"),
                            Path("data/parquet/EURUSD"),Path("data/candles/EURUSD"),
                            a.output,experiment=a.experiment)
        with watchdog:
            return serve(scheduler.cycle,stop,status,poll=a.poll,max_backoff=max(900,a.poll))

if __name__=="__main__":
    raise SystemExit(main())
