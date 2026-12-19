"""Offline fixture journal. Never clears the independent persistent halt."""
from dataclasses import asdict
from decimal import Decimal
import json
import os
import stat
import hashlib
import tempfile
from pathlib import Path
from .drift_detector import Reference, ReturnObservation, DriftState, advance
from .drift_registry import encode
from .supervisor_health import counter
from .processing_lock import lock
from .supervisor_interlock import persist_halt, halt_status
from .monitoring_decode import _pairs, _constant

def record(value):
    return {k:str(v) if type(v) is Decimal else v for k,v in asdict(value).items()}

def publish_record(root,name,value):
    """Publish complete bytes without replacing an existing record."""
    data=encode(value)
    if not 1<=len(data)<=8192:
        raise ValueError("invalid record length")
    fd,temp=tempfile.mkstemp(prefix=".drift-stage-",dir=root)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.link(temp,root/name,follow_symlinks=False)
        directory_fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        os.unlink(temp)

def read(root,name):
    fd=os.open(root/name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as src:
        info=os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:
            raise ValueError("invalid journal record")
        data=src.read(8193)
    if not 1<=len(data)<=8192:
        raise ValueError("invalid record length")
    value=json.loads(data.decode("utf-8"),object_pairs_hook=_pairs,parse_constant=_constant)
    if encode(value)!=data:
        raise ValueError("noncanonical journal record")
    return value

def private_root(directory):
    root=Path(directory)
    info=root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError("private journal required")
    return root

def initialize(directory,reference):
    if type(reference) is not Reference:
        raise ValueError("typed reference required")
    root=Path(directory)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    root=private_root(root)
    with lock(root/"drift-journal-owner"):
        persist_halt(root,"offline_drift_initialization")
        publish_record(root,"reference.json",record(reference))
    return DriftState(reference)

def _replay(root,reference):
    if type(reference) is not Reference or halt_status(root)!="persistent_halt":
        raise ValueError("invalid halted context")
    if read(root,"reference.json")!=record(reference):
        raise ValueError("reference mismatch")
    names=[]
    for entry in root.iterdir():
        if entry.name.startswith("return-"):
            names.append(entry.name)
            if len(names)>10000:
                raise ValueError("journal capacity exceeded")
    state=DriftState(reference)
    last_now=-1
    previous_sha=hashlib.sha256(encode(record(reference))).hexdigest()
    for index,name in enumerate(sorted(names),1):
        if name!=f"return-{index:05d}.json":
            raise ValueError("journal gap")
        item=read(root,name)
        if type(item) is not dict or set(item)!={"observation","now_ms","first_alarm","previous_sha256"}:
            raise ValueError("invalid journal envelope")
        if item["previous_sha256"]!=previous_sha:
            raise ValueError("journal chain mismatch")
        previous_sha=hashlib.sha256(encode(item)).hexdigest()
        fields=dict(item["observation"])
        fields["net_r"]=Decimal(fields["net_r"])
        obs=ReturnObservation(**fields)
        if record(obs)!=item["observation"] or item["now_ms"]<last_now:
            raise ValueError("journal chronology or encoding mismatch")
        state=advance(state,obs,item["now_ms"])
        if state.first_alarm!=item["first_alarm"]:
            raise ValueError("alarm replay mismatch")
        last_now=item["now_ms"]
    return state,last_now,previous_sha

def checkpoint(directory,reference):
    """Export a checkpoint for independent retention."""
    root=private_root(directory)
    with lock(root/"drift-journal-owner"):
        state,_,head=_replay(root,reference)
        return _checkpoint(state,head)

def _checkpoint(state,head):
    return {"protocol":"drift_checkpoint_v1","count":len(state.observations),
            "head_sha256":head,"reference_sha256":hashlib.sha256(encode(record(state.reference))).hexdigest(),
            "first_alarm":state.first_alarm,"trading_authorized":False}

def recover(directory,reference,*,expected_checkpoint=None):
    root=private_root(directory)
    with lock(root/"drift-journal-owner"):
        state,_,head=_replay(root,reference)
        if expected_checkpoint is not None:
            if type(expected_checkpoint) is not dict or encode(expected_checkpoint)!=encode(_checkpoint(state,head)):
                raise ValueError("independent checkpoint mismatch")
        return state

def append(directory,reference,observation,now_ms):
    root=private_root(directory)
    with lock(root/"drift-journal-owner"):
        state,last_now,previous_sha=_replay(root,reference)
        if type(observation) is not ReturnObservation:
            raise ValueError("typed return required")
        counter(now_ms)
        if observation.available_ms>now_ms or now_ms<last_now:
            raise ValueError("invalid assessment clock")
        for prior in state.observations:
            if prior.execution_id==observation.execution_id:
                if prior==observation:
                    return state,"duplicate"
                raise ValueError("execution conflict")
        if now_ms<last_now:
            raise ValueError("assessment clock regression")
        updated=advance(state,observation,now_ms)
        publish_record(root,f"return-{len(updated.observations):05d}.json",
                   {"observation":record(observation),"now_ms":now_ms,"first_alarm":updated.first_alarm,"previous_sha256":previous_sha})
        return updated,"appended"
