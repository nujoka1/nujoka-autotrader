"""Local single-use experiment registry; not a tamper-proof authorization system."""
import hashlib
import json
import os
import stat
from pathlib import Path
from .drift_simulation import manifest, manifest_sha256, SCENARIOS, THRESHOLDS, PATHS
from .drift_calibration import calibrate, confidence_bounds
from .drift_evaluation import evaluate
from .processing_lock import lock

def encode(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def write_once(root,name,value):
    data=encode(value)
    if len(data)>1024*1024:
        raise ValueError("receipt too large")
    fd=os.open(root/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def validate_calibration(result):
    if type(result) is not dict or result.get("manifest_sha256")!=manifest_sha256() or result.get("split")!="calibration" or result.get("trading_authorized") is not False:
        raise ValueError("invalid calibration receipt")
    rows=result.get("rows")
    expected={(s.name,h) for s in SCENARIOS for h in THRESHOLDS}
    if type(rows) is not list or len(rows)!=len(expected):
        raise ValueError("incomplete calibration")
    passing={h:True for h in THRESHOLDS}
    for row in rows:
        key=(row["scenario"],row["threshold"])
        if key not in expected or type(row["threshold"]) is not int or row["paths"]!=PATHS:
            raise ValueError("invalid calibration row")
        expected.remove(key)
        upper=confidence_bounds(row["alarms"],PATHS)[1]
        if row["upper_99"]!=upper or row["passes"] is not (upper<=.05):
            raise ValueError("inconsistent calibration statistics")
        passing[key[1]] &= upper<=.05
    selected=min((h for h in THRESHOLDS if passing[h]),default=None)
    if result.get("selected_threshold")!=selected:
        raise ValueError("inconsistent threshold selection")

def run_once(directory):
    """Reserve before computation; interruption consumes the attempt, never retries."""
    root=Path(directory)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    info=root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError("private owned registry required")
    with lock(root/"drift-owner"):
        write_once(root,"manifest.json",manifest())
        write_once(root,"calibration.started.json",{"manifest_sha256":manifest_sha256()})
        result=calibrate()
        validate_calibration(result)
        write_once(root,"calibration.json",result)
        if result["selected_threshold"] is None:
            outcome={"status":"inconclusive_no_candidate","trading_authorized":False}
        else:
            write_once(root,"evaluation.started.json",{"manifest_sha256":manifest_sha256(),
                       "calibration_sha256":hashlib.sha256(encode(result)).hexdigest()})
            outcome=evaluate(result)
        write_once(root,"outcome.json",outcome)
        return outcome
