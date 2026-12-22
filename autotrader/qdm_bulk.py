"""Independent local QDM monthly acquisition; no broker orders."""
import argparse
import calendar
import csv
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from time import monotonic, sleep
from .processing_lock import lock as acquisition_lock
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

HEADER=["DateTime","Bid","Ask","Volume"]
DEFAULT_ROOT=Path("data/raw/dukascopy/EURUSD")

def months(start,end):
    if start.day!=1 or end.day!=1 or not start<end:
        raise ValueError("month-aligned half-open range required")
    while start<end:
        stop=date(start.year,start.month,calendar.monthrange(start.year,start.month)[1])
        yield start,stop
        start=stop+timedelta(days=1)

def validate(path,start,stop):
    digest=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            digest.update(chunk)
    count=duplicates=0
    first=previous=None
    max_gap_ms=0
    days=set()
    with path.open("r",encoding="utf-8-sig",newline="") as f:
        reader=csv.reader(f)
        if next(reader,None)!=HEADER:
            raise ValueError("unexpected QDM CSV header")
        for row in reader:
            if len(row)!=4:
                raise ValueError("invalid column count")
            stamp=datetime.strptime(row[0],"%Y%m%d %H:%M:%S.%f")
            if not start<=stamp.date()<=stop or stamp.microsecond%1000:
                raise ValueError("timestamp outside bounds or precision")
            bid,ask,volume=map(Decimal,row[1:])
            if not all(x.is_finite() for x in (bid,ask,volume)) or not 0<bid<=ask or volume<0:
                raise ValueError("invalid price/spread/volume")
            if previous is not None:
                if stamp<previous:
                    raise ValueError("reversed timestamps")
                duplicates+=int(stamp==previous)
                max_gap_ms=max(max_gap_ms,(stamp-previous)//timedelta(milliseconds=1))
            if first is None:
                first=stamp
            previous=stamp
            days.add(stamp.date().isoformat())
            count+=1
    if not count:
        raise ValueError("empty dataset")
    return dict(sha256=digest.hexdigest(),bytes=path.stat().st_size,ticks=count,first=first.isoformat(),last=previous.isoformat(),same_timestamp_rows=duplicates,max_gap_ms=max_gap_ms,observed_dates=sorted(days),timezone="unconfirmed",calendar_reconciled=False)

class QdmFailure(RuntimeError):
    def __init__(self, message, *, license_unreachable=False):
        super().__init__(message)
        self.license_unreachable = license_unreachable


LICENSE_RETRY_DELAYS = (60, 120, 300, 600, 900)
_LICENSE_EXIT = (
    "Cannot reach license server after retries.",
    "Exit app - Cannot verify license - the license server is unreachable. "
    "Please check your internet connection and try again.",
)


def license_server_unreachable(returncode, output):
    """Recognize only the observed QDM startup connectivity failure."""
    if returncode != 1 or not isinstance(output, str):
        return False

    lines = output.strip().splitlines()

    if tuple(lines[-2:]) == _LICENSE_EXIT:
        return True

    return bool(lines) and lines[-1] == (
        "Exit app - Invalid license - Error verifying license "
        "on server, check internet connection."
    )


def retry_license_failure(operation, phase, *, safe_to_retry=lambda: True):
    """Retry normal QDM license verification, not other failures."""
    for delay in (*LICENSE_RETRY_DELAYS, None):
        try:
            return operation()
        except QdmFailure as exc:
            if (not exc.license_unreachable or delay is None
                    or not safe_to_retry()):
                raise
            print(f"QDM {phase}: license server unreachable; "
                  f"retrying in {delay} seconds", flush=True)
            sleep(delay)
            if not safe_to_retry():
                raise

def invoke(qdm,args,log):
    phase=args[1]
    start=monotonic()
    print("QDM",phase,"started",flush=True)
    with log.open("ab") as f:
        attempt_offset = f.tell()
        # Inherit the acquisition lock through the direct QDM child so a
        # killed parent cannot release it while that child is still active.
        inherited=tuple(_ACTIVE_LOCK_FDS)
        with subprocess.Popen([str(qdm),*args],cwd=qdm.parent,stdout=f,stderr=subprocess.STDOUT,pass_fds=inherited) as child:
            while True:
                try:
                    rc=child.wait(timeout=30)
                    break
                except subprocess.TimeoutExpired:
                    print("QDM",phase,"running",round(monotonic()-start),"seconds",flush=True)
                except BaseException:
                    child.terminate()
                    try:
                        child.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
                    raise
    if rc:
        # qdm.log is append-only. Never classify a new failure using an
        # earlier attempt's license-server message.
        with log.open("rb") as f:
            end = f.seek(0, os.SEEK_END)
            f.seek(max(attempt_offset, end - 16384))
            output = f.read(16384).decode("utf-8", errors="replace")
        raise QdmFailure("QDM failed (exit "+str(rc)+"); inspect "+str(log),
                         license_unreachable=license_server_unreachable(rc, output))
    print("QDM",phase,"finished",round(monotonic()-start),"seconds",flush=True)

_ACTIVE_LOCK_FDS=[]

def quarantine_staging(folder):
    stage=folder/"staging"
    if not os.path.lexists(stage):
        return None
    if stage.is_symlink() or not stage.is_dir():
        raise ValueError("unexpected staging type")
    archive=Path(tempfile.mkdtemp(prefix="interrupted-",dir=folder))
    stage.rename(archive/"staging")
    print("Preserved interrupted export:",archive,flush=True)
    return archive

def _identity(symbol):
    # Preserve the established EURUSD manifest format. Additional symbols
    # must carry an explicit identity and source so they cannot be mixed.
    if symbol == "EURUSD":
        return {}
    return {"symbol": symbol, "source": "dukascopy", "timeframe": "TICK"}


def _matches_identity(manifest, symbol):
    return all(manifest.get(k) == v for k, v in _identity(symbol).items())


def recover_publication(folder,start,stop,*,symbol="EURUSD"):
    final=folder/"ticks.csv"
    manifest=folder/"manifest.json"
    tmp=folder/"manifest.json.part"
    if not final.exists() or manifest.exists() or not tmp.is_file():
        return False
    m=json.loads(tmp.read_text())
    if not _matches_identity(m,symbol) or m["start"]!=str(start) or m["end_inclusive"]!=str(stop) or validate(final,start,stop)!=m["validation"]:
        raise ValueError("interrupted publication mismatch")
    os.replace(tmp,manifest)
    return True

def acquire(qdm,root,start,stop,reserve_gib=100,*,symbol="EURUSD",verify_after_update=None,phase_observer=None):
    if not isinstance(symbol,str) or not symbol.isascii() or not symbol.isalnum() or symbol != symbol.upper():
        raise ValueError("invalid QDM symbol")
    if symbol != "EURUSD" and (start < date(2016,12,1) or stop >= date(2025,1,1) or start > stop):
        raise ValueError("supplemental development date boundary")
    if phase_observer is not None and (symbol=="EURUSD" or not callable(phase_observer)):
        raise ValueError("supplemental phase observer required")
    def observe(phase):
        if phase_observer is not None:
            phase_observer(phase)
    folder=root/start.strftime("%Y/%m")
    folder.mkdir(parents=True,exist_ok=True)
    final=folder/"ticks.csv"
    manifest=folder/"manifest.json"
    recover_publication(folder,start,stop,symbol=symbol)
    if final.exists() or manifest.exists():
        if not final.exists() or not manifest.exists():
            raise ValueError("incomplete partition: "+str(folder))
        m=json.loads(manifest.read_text())
        if not _matches_identity(m,symbol) or m["start"]!=str(start) or m["end_inclusive"]!=str(stop) or validate(final,start,stop)!=m["validation"]:
            raise ValueError("incomplete or changed partition: "+str(folder))
        observe("reused")
        return "reused"
    if shutil.disk_usage(root).free<reserve_gib*1024**3:
        raise RuntimeError("disk reserve reached")
    quarantine_staging(folder)
    tmp=folder/"manifest.json.part"
    if os.path.lexists(tmp):
        if tmp.is_symlink() or not tmp.is_file():
            raise ValueError("unexpected temporary manifest")
        archive=Path(tempfile.mkdtemp(prefix="interrupted-",dir=folder))
        tmp.rename(archive/"manifest.json.part")
    stage=folder/"staging"
    stage.mkdir(exist_ok=False)
    args=["symbols="+symbol,"datefrom="+start.strftime("%Y.%m.%d"),"dateto="+stop.strftime("%Y.%m.%d")]
    log=folder/"qdm.log"
    def run_phase(command):
        if symbol == "EURUSD":
            return invoke(qdm, command, log)
        def safe_to_retry():
            return (not stage.is_symlink() and stage.is_dir()
                    and not any(stage.iterdir())
                    and shutil.disk_usage(root).free >= reserve_gib * 1024**3)
        return retry_license_failure(lambda: invoke(qdm, command, log),
                                     command[1], safe_to_retry=safe_to_retry)

    observe("update_started")
    run_phase(["-data","action=update",*args,"overwrite=false"])
    observe("update_completed")
    if verify_after_update is not None:
        verify_after_update()
        observe("timezone_verified")
    observe("export_started")
    run_phase(["-data","action=export",*args,"timeframe=TICK","format=Generic tick format (comma delimited)","outputdir="+str(stage.resolve())])
    observe("export_completed")
    candidates=list(stage.glob("*.csv"))
    if len(candidates)!=1:
        raise ValueError("expected exactly one exported CSV")
    if symbol != "EURUSD" and (candidates[0].is_symlink() or not candidates[0].is_file() or not candidates[0].name.startswith(symbol+"-")):
        raise ValueError("unexpected supplemental export identity")
    info=validate(candidates[0],start,stop)
    observe("validated")
    # A nonempty export is not proof of full monthly coverage.
    # Keep structural validation separate from calendar completeness.
    tmp=folder/"manifest.json.part"
    tmp.write_text(json.dumps(dict(start=str(start),end_inclusive=str(stop),validation=info,**_identity(symbol)),indent=2)+"\n")
    os.replace(candidates[0],final)
    os.replace(tmp,manifest)
    if not any(stage.iterdir()):
        stage.rmdir()
    observe("published")
    return "structural_only"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--qdm",type=Path,default=Path.home()/"Applications/AutoTrader-QDM/qdmcli")
    p.add_argument("--root",type=Path,default=DEFAULT_ROOT)
    p.add_argument("--start",type=date.fromisoformat,default=date(2016,12,1))
    p.add_argument("--end",type=date.fromisoformat,default=date(2026,12,1))
    p.add_argument("--pilot",type=Path)
    a=p.parse_args()
    if a.pilot:
        print(json.dumps(validate(a.pilot,date(2016,12,1),date(2016,12,8)),indent=2))
        return
    qdm=a.qdm.resolve(strict=True)
    root=a.root.resolve()
    root.mkdir(parents=True,exist_ok=True)
    lock=root/".qdm-bulk.lock"
    with acquisition_lock(lock) as fd:
        _ACTIVE_LOCK_FDS.append(fd)
        try:
            for start,stop in months(a.start,a.end):
                print(start,"acquisition_started",flush=True)
                print(start,acquire(qdm,root,start,stop),flush=True)
        finally:
            _ACTIVE_LOCK_FDS.remove(fd)

if __name__=="__main__":
    main()
