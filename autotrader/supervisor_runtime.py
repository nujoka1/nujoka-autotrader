"""Offline supervisor publication primitives; no broker or dispatch."""
import json
import os
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from .supervisor_health import Clock, Heartbeat, assess
from .processing_lock import lock


def read_clock():
    boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    return Clock(boot,time.monotonic_ns()//1_000_000,time.time_ns()//1_000_000)


def publish(path, payload):
    path=Path(path)
    raw=json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if len(raw)>8192:
        raise ValueError("oversized health publication")
    fd,name=tempfile.mkstemp(prefix=".supervisor-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name,path)
        directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def run_fixture(directory, observations, *, clock=read_clock):
    """Bounded synchronous fixture loop, intended for a dedicated process.

    Observations are synthetic; this is not a live feed or authenticated IPC.
    """
    directory=Path(directory)
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    with lock(directory/"supervisor-owner"):
        previous=None
        halted=True
        for index,observation in enumerate(observations):
            if index>=10000:
                raise ValueError("fixture observation limit")
            now=clock()
            health=assess(now,observation,previous)
            publish(directory/"health.json",{
                "protocol":"supervisor_fixture_v1",
                "clock":asdict(now),
                "health":asdict(health),
                "halted":halted,
                "trading_authorized":False,
            })
            if not health.healthy:
                return health
            previous=observation
        return None
