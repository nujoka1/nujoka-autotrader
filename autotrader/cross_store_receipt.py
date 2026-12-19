"""Offline cross-store publication primitive; never authorizes trading."""
import hashlib
from pathlib import Path
from .processing_lock import lock
from .supervisor_runtime import publish
from .supervisor_process import read_bounded
from .supervisor_interlock import persist_halt

def digest(value):
    if type(value) is not str or len(value)!=64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("invalid digest")
    return value

def publish_monitoring(directory, *, receipt_sha256, intent_id, config_sha256,
                       event_payload, prior_sha256, operation_seq, append_verified):
    """One outstanding operation; interruption blocks further publication."""
    root=Path(directory)
    if type(event_payload) is not bytes or not 1<=len(event_payload)<=8192:
        raise ValueError("invalid event payload")
    if type(operation_seq) is not int or operation_seq<0:
        raise ValueError("invalid operation checkpoint")
    request={"protocol":"cross_store_monitoring_v1",
             "receipt_sha256":digest(receipt_sha256),"intent_id":digest(intent_id),
             "config_sha256":digest(config_sha256),"prior_sha256":digest(prior_sha256),
             "operation_seq":operation_seq,"request_sha256":hashlib.sha256(event_payload).hexdigest(),
             "trading_authorized":False,"flatten_authorized":False}
    persist_halt(root,"cross_store_monitoring")
    path=root/"cross-store-monitoring.json"
    with lock(root/"cross-store-owner"):
        if path.exists() or path.is_symlink():
            old=read_bounded(path)
            if (type(old) is not dict or old.get("status")!="complete"
                    or set(old)!=set(request)|{"status","result_sha256"}
                    or any(old.get(k)!=request[k] for k in ("protocol","receipt_sha256","intent_id","config_sha256","trading_authorized","flatten_authorized"))
                    or digest(old.get("result_sha256"))!=prior_sha256
                    or type(old.get("operation_seq")) is not int
                    or old["operation_seq"]>operation_seq):
                raise ValueError("unresolved or inconsistent cross-store receipt")
        publish(path,dict(request,status="pending"))
        result=append_verified()
        result_sha256=digest(result)
        publish(path,dict(request,status="complete",result_sha256=result_sha256))
        return result_sha256
