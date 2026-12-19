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
            if path.is_symlink():
                raise ValueError("unsafe receipt path")
            old=read_bounded(path)
            if (type(old) is not dict or old.get("status")!="complete"
                    or set(old)!=set(request)|{"status","result_sha256"}
                    or any(old.get(k)!=request[k] for k in ("protocol","receipt_sha256","intent_id","config_sha256","trading_authorized","flatten_authorized"))
                    or digest(old.get("result_sha256"))!=prior_sha256
                    or old.get("trading_authorized") is not False
                    or old.get("flatten_authorized") is not False
                    or type(old.get("operation_seq")) is not int
                    or old["operation_seq"]<0
                    or old["operation_seq"]>operation_seq):
                raise ValueError("unresolved or inconsistent cross-store receipt")
        if path.exists():
            digest(old.get("prior_sha256"))
            digest(old.get("request_sha256"))
        publish(path,dict(request,status="pending"))
        result=append_verified()
        result_sha256=digest(result)
        publish(path,dict(request,status="complete",result_sha256=result_sha256))
        return result_sha256

def inspect_monitoring_receipt(directory, *, receipt_sha256, intent_id,
                               config_sha256, current_sha256, operation_seq):
    """Read-only diagnostic of receipt association; pending never implies completion."""
    root=Path(directory)
    identity={"receipt_sha256":digest(receipt_sha256),"intent_id":digest(intent_id),
              "config_sha256":digest(config_sha256)}
    digest(current_sha256)
    if type(operation_seq) is not int or operation_seq<0:
        raise ValueError("invalid checkpoint")
    with lock(root/"cross-store-owner"):
        path=root/"cross-store-monitoring.json"
        if not path.exists() or path.is_symlink():
            raise ValueError("missing or unsafe cross-store receipt")
        row=read_bounded(path)
        common={"protocol","receipt_sha256","intent_id","config_sha256","prior_sha256",
                "operation_seq","request_sha256","trading_authorized","flatten_authorized","status"}
        if (type(row) is not dict or row.get("protocol")!="cross_store_monitoring_v1"
                or any(row.get(k)!=v for k,v in identity.items())
                or row.get("trading_authorized") is not False
                or row.get("flatten_authorized") is not False
                or type(row.get("operation_seq")) is not int
                or not 0<=row["operation_seq"]<=operation_seq):
            raise ValueError("invalid receipt association")
        digest(row.get("request_sha256"))
        prior=digest(row.get("prior_sha256"))
        if row.get("status")=="pending" and set(row)==common:
            return "pending_prior_consistent" if current_sha256==prior else "pending_state_changed"
        if row.get("status")=="complete" and set(row)==common|{"result_sha256"}:
            if digest(row["result_sha256"])!=current_sha256:
                raise ValueError("monitoring checkpoint mismatch")
            return "complete_consistent_halted"
        raise ValueError("invalid receipt status")
