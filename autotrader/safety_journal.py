"""Local synthetic evidence journal; hashes are integrity checks, not signatures."""
import hashlib
import json
import os
from pathlib import Path
from dataclasses import asdict
from .processing_lock import lock
from .integrated_safety import SafetyAssessment
from .supervisor_health import Clock
from .supervisor_interlock import persist_halt
from .supervisor_process import read_bounded

LIMIT=10000
GENESIS="0"*64

def encode(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()

def _replay(root):
    paths=sorted(root.glob("*.json"))
    if len(paths)>LIMIT:
        raise ValueError("journal limit")
    head=GENESIS
    previous=None
    for seq,path in enumerate(paths,1):
        if path.name!=f"{seq:08d}.json":
            raise ValueError("journal sequence mismatch")
        row=read_bounded(path)
        if type(row) is not dict or set(row)!={"payload","sha256"}:
            raise ValueError("invalid journal record")
        p=row["payload"]
        if (type(p) is not dict or set(p)!={"sequence","previous","clock","assessment","trading_authorized","flatten_authorized"}
                or type(p["sequence"]) is not int or p["sequence"]!=seq
                or p["previous"]!=head or digest(p)!=row["sha256"]
                or p["trading_authorized"] is not False or p["flatten_authorized"] is not False):
            raise ValueError("journal integrity mismatch")
        clock=Clock(**p["clock"])
        assessment=SafetyAssessment(**p["assessment"])
        if (type(assessment.reconciliation_required) is not bool or type(assessment.drift_qualified) is not bool
                or assessment.drift_qualified or type(assessment.worker_reason) is not str
                or type(assessment.recovery_status) is not str):
            raise ValueError("invalid diagnostic")
        if previous is not None and clock.utc_ms<previous.utc_ms:
            raise ValueError("clock regression")
        previous=clock
        head=row["sha256"]
    return len(paths),head,previous

def recover(directory, *, expected_checkpoint=None):
    root=Path(directory)/"safety-journal"
    if not root.is_dir() or root.is_symlink():
        raise ValueError("missing journal")
    with lock(root/"owner"):
        count,head,_=_replay(root)
        if expected_checkpoint is not None:
            if (type(expected_checkpoint) is not tuple or len(expected_checkpoint)!=2
                    or type(expected_checkpoint[0]) is not int
                    or type(expected_checkpoint[1]) is not str
                    or expected_checkpoint!=(count,head)):
                raise ValueError("external checkpoint mismatch")
        return count,head

def append(directory,clock,assessment):
    if type(clock) is not Clock or type(assessment) is not SafetyAssessment:
        raise ValueError("typed evidence required")
    if (type(assessment.reconciliation_required) is not bool or assessment.drift_qualified is not False
            or type(assessment.worker_reason) is not str or type(assessment.recovery_status) is not str):
        raise ValueError("invalid diagnostic")
    directory=Path(directory)
    persist_halt(directory,"safety_journal")
    root=directory/"safety-journal"
    root.mkdir(mode=0o700,exist_ok=True)
    if root.is_symlink():
        raise ValueError("invalid journal directory")
    with lock(root/"owner"):
        count,head,previous=_replay(root)
        if count>=LIMIT or (previous is not None and clock.utc_ms<previous.utc_ms):
            raise ValueError("journal limit or clock regression")
        payload={"sequence":count+1,"previous":head,"clock":asdict(clock),
                 "assessment":asdict(assessment),"trading_authorized":False,"flatten_authorized":False}
        row={"payload":payload,"sha256":digest(payload)}
        raw=encode(row)
        if len(raw)>8192:
            raise ValueError("oversized journal record")
        path=root/f"{count+1:08d}.json"
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return count+1,row["sha256"]

def validate_snapshot(directory):
    """Read-only consistency check; never repairs or authorizes execution."""
    from .supervisor_interlock import halt_status
    directory=Path(directory)
    root=directory/"safety-journal"
    if not root.is_dir() or root.is_symlink():
        raise ValueError("missing journal")
    with lock(directory/"integrated-safety-owner"):
        with lock(root/"owner"):
            if halt_status(directory)!="persistent_halt":
                raise ValueError("missing halt evidence")
            count,head,_=_replay(root)
            if not count:
                raise ValueError("empty journal")
            row=read_bounded(root/f"{count:08d}.json")
            p=row["payload"]
            expected={"protocol":"integrated_safety_fixture_v1",
                      "clock":p["clock"],"assessment":p["assessment"],
                      "journal_sequence":count,"journal_sha256":head,
                      "trading_authorized":False,"flatten_authorized":False}
            actual=read_bounded(directory/"integrated-safety.json")
            if encode(actual)!=encode(expected):
                raise ValueError("snapshot journal mismatch")
            return count,head

def reconstruct_snapshot(directory, *, expected_checkpoint):
    """Repair only a missing snapshot or an exact older journal projection."""
    from .supervisor_interlock import halt_status
    from .supervisor_runtime import publish
    directory=Path(directory)
    root=directory/"safety-journal"
    if not root.is_dir() or root.is_symlink():
        raise ValueError("missing journal")
    def projection(seq):
        row=read_bounded(root/f"{seq:08d}.json")
        p=row["payload"]
        return {"protocol":"integrated_safety_fixture_v1",
                "clock":p["clock"],"assessment":p["assessment"],
                "journal_sequence":seq,"journal_sha256":row["sha256"],
                "trading_authorized":False,"flatten_authorized":False}
    with lock(directory/"integrated-safety-owner"):
        with lock(root/"owner"):
            if halt_status(directory)!="persistent_halt":
                raise ValueError("missing halt evidence")
            count,head,_=_replay(root)
            if (not count or type(expected_checkpoint) is not tuple
                    or len(expected_checkpoint)!=2
                    or type(expected_checkpoint[0]) is not int
                    or type(expected_checkpoint[1]) is not str
                    or expected_checkpoint!=(count,head)):
                raise ValueError("checkpoint mismatch")
            path=directory/"integrated-safety.json"
            if path.is_symlink():
                raise ValueError("invalid snapshot path")
            if path.exists():
                actual=read_bounded(path)
                seq=actual.get("journal_sequence") if type(actual) is dict else None
                if (type(seq) is not int or not 1<=seq<=count
                        or encode(actual)!=encode(projection(seq))):
                    raise ValueError("preserve inconsistent snapshot")
                if seq==count:
                    return count,head
            publish(path,projection(count))
            return count,head
