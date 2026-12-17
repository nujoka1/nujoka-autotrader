"""Read-only normalized broker snapshot comparison; never authorizes dispatch."""
from dataclasses import dataclass
from decimal import Decimal

@dataclass(frozen=True)
class BrokerSnapshot:
    account_key:str
    environment:str
    currency:str
    balance:Decimal
    equity:Decimal
    free_margin:Decimal
    position_ids:tuple
    order_ids:tuple
    observed_ms:int
    permissions_verified:bool=False
    complete:bool=False

def money(raw,digits):
    if type(raw) is not int or type(digits) is not int or not 0<=digits<=8:
        raise ValueError("invalid monetary encoding")
    return Decimal(raw).scaleb(-digits)

def compare(snapshot,expected_account,now_ms,local_active=None,max_age_ms=2000):
    issues=[]
    if not isinstance(snapshot,BrokerSnapshot):
        return ("missing_snapshot",)
    if not expected_account or snapshot.account_key!=expected_account:
        issues.append("account_mismatch")
    if snapshot.environment!="demo" or snapshot.currency!="USD":
        issues.append("unsupported_account")
    if snapshot.complete is not True or snapshot.permissions_verified is not True:
        issues.append("incomplete_or_unverified")
    if any(type(v) is not int for v in (now_ms,snapshot.observed_ms,max_age_ms)) or not 0<max_age_ms<=10000 or not 0<=snapshot.observed_ms<=now_ms or now_ms-snapshot.observed_ms>max_age_ms:
        issues.append("stale_or_invalid_clock")
    vals=(snapshot.balance,snapshot.equity,snapshot.free_margin)
    if any(not isinstance(v,Decimal) or not v.is_finite() for v in vals) or not (snapshot.balance>=0 and snapshot.equity>0 and 0<=snapshot.free_margin<=snapshot.equity):
        issues.append("invalid_financial_state")
    for name,ids in (("positions",snapshot.position_ids),("orders",snapshot.order_ids)):
        if not isinstance(ids,tuple) or any(type(i) is not int or i<=0 for i in ids) or len(set(ids))!=len(ids):
            issues.append("invalid_"+name)
        elif ids:
            issues.append("unexpected_"+name)
    if local_active is not None:
        issues.append("unresolved_local_reservation")
    return tuple(issues)

def reconcile(ledger,snapshot,expected_account,now_ms):
    # Flat-only policy: simulated reservations have no broker identity.
    # Atomic check and halt under the ledger's write transaction.
    with ledger.transaction():
        issues=compare(snapshot,expected_account,now_ms,ledger.active())
        if issues:
            ledger.db.execute("UPDATE control SET halted=1 WHERE id=1")
        ledger.event("broker_readonly_check",None,{"issues":list(issues),"dispatch_authorized":False})
    return {"consistent_flat_snapshot":not issues,"issues":issues,"dispatch_authorized":False}
