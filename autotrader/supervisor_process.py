"""Independent offline fixture monitor. No admission or dispatch authority."""
import argparse
import json
import os
import stat
import time
from dataclasses import asdict
from pathlib import Path
from .processing_lock import lock
from .supervisor_health import Clock, Heartbeat, assess
from .supervisor_runtime import read_clock, publish
from .supervisor_faults import record_fault


def read_bounded(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("regular file required")
        raw=stream.read(8193)
    if len(raw)>8192:
        raise ValueError("oversized record")
    return json.loads(raw)


def read_observation(path):
    data=read_bounded(path)
    data["clock"]=Clock(**data["clock"])
    return Heartbeat(**data)


def publication_fresh(path, now):
    """Liveness only, never permission to trade."""
    try:
        data=read_bounded(path)
        stamp=Clock(**data["clock"])
        return (type(now) is Clock and data["protocol"]=="supervisor_fixture_v1"
                and data["trading_authorized"] is False and data["halted"] is True
                and now.boot==stamp.boot
                and 0<=now.monotonic_ms-stamp.monotonic_ms<5000
                and 0<=now.utc_ms-stamp.utc_ms<5000
                and abs((now.utc_ms-stamp.utc_ms)-(now.monotonic_ms-stamp.monotonic_ms))<=1000)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return False


def monitor(directory, *, cycles=60, interval_ms=250):
    from .supervisor_interlock import persist_halt
    if type(cycles) is not int or not 1<=cycles<=10000:
        raise ValueError("invalid cycle limit")
    if type(interval_ms) is not int or not 100<=interval_ms<=1000:
        raise ValueError("invalid interval")
    directory=Path(directory)
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    with lock(directory/"supervisor-owner"):
        persist_halt(directory,"offline_startup")
        previous=None
        for index in range(cycles):
            now=read_clock()
            try:
                observation=read_observation(directory/"worker.json")
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                observation=None
            # Re-reading an unchanged heartbeat is not a new sequence.
            health=assess(now,observation,None if observation==previous else previous)
            if not health.healthy:
                persist_halt(directory,health.reasons[0])
                record_fault(directory,now,health)
            publish(directory/"health.json",{
                "protocol":"supervisor_fixture_v1","clock":asdict(now),
                "health":asdict(health),"halted":True,"trading_authorized":False,
            })
            if not health.healthy:
                return 1
            previous=observation
            if index+1<cycles:
                time.sleep(interval_ms/1000)
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--cycles",type=int,default=60)
    parser.add_argument("--interval-ms",type=int,default=250)
    args=parser.parse_args()
    return monitor(args.directory,cycles=args.cycles,interval_ms=args.interval_ms)


if __name__=="__main__":
    raise SystemExit(main())
