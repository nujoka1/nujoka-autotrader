"""Independent offline fixture monitor. No admission or dispatch authority."""
import argparse
import json
import os
import socket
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
    # Bound structural nesting before decoding, independently of interpreter limits.
    depth=0
    quoted=False
    escaped=False
    for byte in raw:
        if quoted:
            if escaped:
                escaped=False
            elif byte==92:
                escaped=True
            elif byte==34:
                quoted=False
        elif byte==34:
            quoted=True
        elif byte in (91,123):
            depth+=1
            if depth>16:
                raise ValueError("excessive JSON nesting")
        elif byte in (93,125):
            depth-=1
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key]=value
        return result
    def reject_constant(value):
        raise ValueError("nonfinite JSON constant")
    try:
        return json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant)
    except RecursionError as exc:
        raise ValueError("excessive JSON nesting") from exc


def read_observation(path):
    data=read_bounded(path)
    data["clock"]=Clock(**data["clock"])
    return Heartbeat(**data)


def publication_valid(data, now):
    """Validate one publication snapshot; liveness only."""
    try:
        stamp=Clock(**data["clock"])
        return (type(now) is Clock and data["protocol"]=="supervisor_fixture_v1"
                and data["trading_authorized"] is False and data["halted"] is True
                and now.boot==stamp.boot
                and 0<=now.monotonic_ms-stamp.monotonic_ms<5000
                and 0<=now.utc_ms-stamp.utc_ms<5000
                and abs((now.utc_ms-stamp.utc_ms)-(now.monotonic_ms-stamp.monotonic_ms))<=1000)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return False


def publication_fresh(path, now):
    try:
        return publication_valid(read_bounded(path),now)
    except (OSError,ValueError,TypeError):
        return False


def monitor(directory, *, cycles=60, interval_ms=250, probe_channel=None):
    from .supervisor_interlock import persist_halt, halt_status
    from .supervisor_channel import receive_challenge, send_publication
    if type(cycles) is not int or not 1<=cycles<=10000:
        raise ValueError("invalid cycle limit")
    if type(interval_ms) is not int or not 100<=interval_ms<=1000:
        raise ValueError("invalid interval")
    directory=Path(directory)
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    with lock(directory/"supervisor-owner"):
        persist_halt(directory,"offline_startup")
        previous=None
        challenge=None
        for index in range(cycles):
            if probe_channel is not None and halt_status(directory)!="persistent_halt":
                return 1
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
            publication={
                "protocol":"supervisor_fixture_v1","clock":asdict(now),
                "health":asdict(health),"halted":True,"trading_authorized":False,
            }
            publish(directory/"health.json",publication)
            # A request received during the preceding wait is answered only
            # after a new independent assessment, never from cached health.
            if challenge is not None:
                if halt_status(directory)!="persistent_halt":
                    return 1
                send_publication(probe_channel,challenge,publication)
            if not health.healthy:
                return 1
            previous=observation
            if index+1<cycles:
                if probe_channel is None:
                    time.sleep(interval_ms/1000)
                else:
                    try:
                        challenge=receive_challenge(probe_channel,interval_ms)
                    except EOFError:
                        return 0
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--cycles",type=int,default=60)
    parser.add_argument("--interval-ms",type=int,default=250)
    parser.add_argument("--probe-fd",type=int,help="inherited synthetic challenge socket")
    args=parser.parse_args()
    if args.probe_fd is not None:
        if args.probe_fd < 3:
            parser.error("inherited socket descriptor required")
        with socket.socket(fileno=args.probe_fd) as channel:
            if channel.family != socket.AF_UNIX or channel.type != socket.SOCK_SEQPACKET:
                parser.error("Unix sequence packet socket required")
            return monitor(args.directory,cycles=args.cycles,interval_ms=args.interval_ms,
                           probe_channel=channel)
    return monitor(args.directory,cycles=args.cycles,interval_ms=args.interval_ms)


if __name__=="__main__":
    raise SystemExit(main())
