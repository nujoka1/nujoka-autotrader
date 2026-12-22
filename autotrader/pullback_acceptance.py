"""AT-M010 offline synthetic acceptance contract; never a promotion authority.

No historical loader, broker, approval store, holdout access, or private keys.
A positive fixture result demonstrates mechanics only. It cannot establish
independent trust custody, truthful evidence, or a real economic edge.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .calendar_qualification import canonical
from .development_boundary import START, END
from .pullback_execution import Candidate
from .pullback_loss_journal import MODES

PROTOCOL = "pullback_frozen_candidate_fixture_v1"
OPENSSL = "/usr/bin/openssl"
ED25519_PREFIX = "302a300506032b6570032100"
SCENARIOS = ("base","adverse_costs","adverse_timing")
# Fixed fixture-only admission thresholds, deliberately not real strategy
# acceptance criteria. Never apply these to a real candidate.
MIN_TRADES = 20
MIN_FOLDS = 3
MIN_YEARS = 2
MAX_DRAWDOWN_R = Fraction(5)
FAMILY_ALPHA = Fraction(1,20)
MAX_REVIEW_AGE = timedelta(hours=24)
MAX_COUNT = 1_000_000
MAX_FOLDS = 64
MAX_CANONICAL_BYTES = 262_144

# Typed positive assertions are independently reviewed *fixture* claims,
# not a substitute for inspecting the real evidence behind them.
CHECKS = (
    ("governance",("branch_protection","independent_custody","holdout_sealed","contamination_audit")),
    ("trial",("registered_before_run","single_candidate","prior_trials_accounted","approval_consumed")),
    ("data",("origin","hashes","timezone","calendar","availability","coverage")),
    ("cost_capital",("bid_ask_execution","commission","slippage","latency","financing","margin",
                      "continuous_capital","intratrade_drawdown","stress_rerun","demo_calibration_fixture")),
    ("statistics",("chronological_splits","purge_embargo","multiplicity_adjusted","negative_controls",
                     "walkforward","baseline_comparison")),
    ("runtime_safety",("independent_supervisor","protective_stop","reconciliation",
                       "failure_injection","no_order_authority")),
    ("reproducibility",("git_identity","configuration","data_identity","environment","exact_replay")),
)
CONTEXT_CHECKS=("qualified_context_fixture","synchronized_availability","paired_control")
SEAL_FIELDS=("schema","synthetic_only","trial_id","candidate","candidate_sha256",
             "implementation_sha256","registration_sha256","data_sha256","calendar_sha256",
             "cost_sha256","benchmark_sha256","criteria_sha256","development_start","development_end_exclusive","frozen_utc")
EVIDENCE_FIELDS=("kind","seal_sha256","created_utc","payload","artifact_sha256")


class ContractError(ValueError):
    """Fixed-code validation error; no caller payload in diagnostic."""


@dataclass(frozen=True)
class AcceptanceDecision:
    status: str
    reasons: tuple[str,...]
    seal_sha256: str | None = None
    packet_sha256: str | None = None
    fixture_criteria_met: bool = False

    @property
    def research_accepted(self):
        return False

    @property
    def trading_authorized(self):
        return False

    @property
    def holdout_authorized(self):
        return False

    @property
    def paper_authorized(self):
        return False

    @property
    def selected_candidate(self):
        return None


def identity(value):
    data=canonical(value)
    if len(data)>MAX_CANONICAL_BYTES:
        raise ContractError("oversized canonical fixture artifact")
    return sha256(data).hexdigest()


def _snapshot(value):
    """Copy bounded plain JSON types before validation; never invoke hooks."""
    remaining=50_000

    def copy(node,depth):
        nonlocal remaining
        remaining-=1
        if remaining<0 or depth>16:
            raise ContractError("fixture snapshot exceeds bounds")
        if node is None or type(node) is bool:
            return node
        if type(node) is int and abs(node)<=10**18:
            return node
        if type(node) is str and len(node)<=2048:
            return node
        if type(node) is list and len(node)<=remaining:
            return [copy(item,depth+1) for item in node]
        if type(node) is dict and len(node)<=remaining:
            result={}
            for key,item in node.items():
                if type(key) is not str or len(key)>128:
                    raise ContractError("invalid fixture snapshot key")
                result[key]=copy(item,depth+1)
            return result
        raise ContractError("invalid plain fixture snapshot value")

    return copy(value,0)


def _keys(obj,fields):
    if type(obj) is not dict or set(obj)!=set(fields):
        raise ContractError("unexpected fixture fields")


def _hex(value,length=64):
    if type(value) is not str or not re.fullmatch(f"[0-9a-f]{{{length}}}",value):
        raise ContractError("invalid lowercase hex identity")
    return value


def _utc(value):
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",value):
        raise ContractError("explicit second-aligned UTC fixture timestamp required")
    return datetime.strptime(value,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _day(value):
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d\d-\d\d",value):
        raise ContractError("exact ISO calendar date required")
    return date.fromisoformat(value)


def _interval(start,end):
    lo,hi=_day(start),_day(end)
    if not START<=lo<hi<=END:
        raise ContractError("development interval required")
    return lo,hi


def _integer(value,lo=0,hi=MAX_COUNT):
    if type(value) is not int or not lo<=value<=hi:
        raise ContractError("invalid bounded fixture count")
    return value


def _ratio(value):
    # Exact canonical rational strings only; no NaN, infinity, binary float,
    # ambiguous decimal, or unbounded numerator/denominator.
    if type(value) is not str or not re.fullmatch(r"-?(0|[1-9][0-9]{0,17})/[1-9][0-9]{0,17}",value):
        raise ContractError("invalid canonical rational")
    n,d=map(int,value.split("/"))
    f=Fraction(n,d)
    if value!=f"{f.numerator}/{f.denominator}":
        raise ContractError("noncanonical rational")
    return f


def criteria():
    return {"schema":PROTOCOL,"synthetic_only":True,"scenario_names":list(SCENARIOS),
        "minimum_trades":MIN_TRADES,"minimum_folds":MIN_FOLDS,"minimum_years":MIN_YEARS,
        "max_drawdown_r":f"{MAX_DRAWDOWN_R.numerator}/{MAX_DRAWDOWN_R.denominator}",
        "max_adjusted_p":f"{FAMILY_ALPHA.numerator}/{FAMILY_ALPHA.denominator}",
        "positive_net_lower_bound_and_every_fold":True,
        "positive_delta_vs_frozen_benchmark":True,
        "context_positive_paired_delta_all_scenarios":True,
        "required_fixture_checks":{k:list(v) for k,v in CHECKS},
        "optional_context_checks":list(CONTEXT_CHECKS),
        "maximum_review_age_seconds":int(MAX_REVIEW_AGE.total_seconds()),
        "authorization":"none"}


def _candidate(value):
    _keys(value,("market","confirmation","exit_mode","loss_mode","context_mode","policy_sha256"))
    for field in ("market","confirmation","exit_mode","loss_mode","context_mode"):
        if type(value[field]) is not str:
            raise ContractError("typed candidate configuration required")
    Candidate(value["market"],value["confirmation"],value["exit_mode"])
    if value["loss_mode"] not in MODES or value["context_mode"] not in ("none","majority"):
        raise ContractError("unknown loss or context hypothesis")
    _hex(value["policy_sha256"])
    return identity(value)


def validate_seal(seal):
    _keys(seal,SEAL_FIELDS)
    if seal["schema"]!=PROTOCOL or seal["synthetic_only"] is not True:
        raise ContractError("only synthetic acceptance proposals supported")
    if type(seal["trial_id"]) is not str or not re.fullmatch(r"fixture-[a-z0-9_-]{1,60}",seal["trial_id"]):
        raise ContractError("fixture trial identity required")
    if _candidate(seal["candidate"])!=_hex(seal["candidate_sha256"]):
        raise ContractError("candidate identity mismatch")
    for k in ("implementation_sha256","registration_sha256","data_sha256","calendar_sha256",
              "cost_sha256","benchmark_sha256"):
        _hex(seal[k])
    if seal["criteria_sha256"]!=identity(criteria()):
        raise ContractError("frozen fixture criteria mismatch")
    _interval(seal["development_start"],seal["development_end_exclusive"])
    _utc(seal["frozen_utc"])
    return identity(seal)


def _validate_trust(trust):
    _keys(trust,("schema","synthetic_only","keys","revoked"))
    if trust["schema"]!=PROTOCOL or trust["synthetic_only"] is not True:
        raise ContractError("only fixture trust policy supported")
    keys=trust["keys"]
    if type(keys) is not dict or len(keys)!=2:
        raise ContractError("two isolated test roles required")
    principals=set()
    roles=set()
    for key_id,key in keys.items():
        _hex(key_id)
        _keys(key,("principal","role","public_der_hex"))
        if type(key["principal"]) is not str or not re.fullmatch(r"test-[a-z0-9_-]{1,60}",key["principal"]):
            raise ContractError("test-only principal required")
        material=_hex(key["public_der_hex"],88)
        if not material.startswith(ED25519_PREFIX) or sha256(bytes.fromhex(material)).hexdigest()!=key_id:
            raise ContractError("invalid Ed25519 public key identity")
        if key["role"] not in ("proposer","reviewer") or key["role"] in roles or key["principal"] in principals:
            raise ContractError("role and principal separation required")
        roles.add(key["role"])
        principals.add(key["principal"])
    revoked=trust["revoked"]
    if type(revoked) is not list or any(type(v) is not str or v not in keys for v in revoked):
        raise ContractError("invalid fixture revocation list")
    if revoked!=sorted(set(revoked)):
        raise ContractError("noncanonical revocation list")
    return identity(trust)


def signing_bytes(claims):
    return b"NUJOKA-PULLBACK-FIXTURE-ACCEPTANCE-V1\x00"+canonical(claims)


def _verify_signature(public_der_hex,signature,message):
    _hex(signature,128)
    # Standard OS-provided Ed25519, no shell or caller-controlled command.
    # Only the public verification key and synthetic claims reach temp files.
    with TemporaryDirectory(prefix="at-m010-verify-") as temp:
        root=Path(temp)
        key,data,sig=(root/name for name in ("key.der","claims.bin","signature.bin"))
        key.write_bytes(bytes.fromhex(public_der_hex))
        data.write_bytes(message)
        sig.write_bytes(bytes.fromhex(signature))
        result=subprocess.run([OPENSSL,"pkeyutl","-verify","-pubin","-keyform","DER",
                               "-inkey",str(key),"-rawin","-in",str(data),"-sigfile",str(sig)],
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                            timeout=5,env={"PATH":"/usr/bin:/bin","LANG":"C"},check=False)
        if result.returncode!=0:
            raise ContractError("invalid fixture review signature")


def freeze_claims(seal,trust,*,issued_utc,expires_utc):
    seal_sha=validate_seal(seal)
    trust_sha=_validate_trust(trust)
    if issued_utc!=seal["frozen_utc"]:
        raise ContractError("freeze timestamp mismatch")
    _window(issued_utc,expires_utc)
    return {"schema":PROTOCOL,"phase":"freeze","synthetic_only":True,
            "seal_sha256":seal_sha,"trust_sha256":trust_sha,
            "issued_utc":issued_utc,"expires_utc":expires_utc,
            "disposition":"freeze_fixture_only"}


def review_claims(seal,trust,freeze_sha256,packet_sha256,*,issued_utc,expires_utc):
    _window(issued_utc,expires_utc)
    return {"schema":PROTOCOL,"phase":"review","synthetic_only":True,
            "seal_sha256":validate_seal(seal),"trust_sha256":_validate_trust(trust),
            "freeze_sha256":_hex(freeze_sha256),"packet_sha256":_hex(packet_sha256),
            "issued_utc":issued_utc,"expires_utc":expires_utc,
            "disposition":"review_fixture_only"}


def _window(issued,expires,now=None):
    lo,hi=_utc(issued),_utc(expires)
    if not timedelta(0)<hi-lo<=MAX_REVIEW_AGE:
        raise ContractError("invalid fixture signature validity interval")
    if now is not None and not lo<=now<hi:
        raise ContractError("signature not yet valid or expired")
    return lo,hi


def _verify_envelope(envelope,expected,trust):
    _keys(envelope,("claims","signatures"))
    _keys(envelope["claims"],expected.keys())
    if canonical(envelope["claims"])!=canonical(expected):
        raise ContractError("signed claims mismatch")
    _keys(envelope["signatures"],("proposer","reviewer"))
    by_role={key["role"]:(kid,key) for kid,key in trust["keys"].items()}
    for role in ("proposer","reviewer"):
        kid,key=by_role[role]
        if kid in trust["revoked"]:
            raise ContractError("fixture signer revoked")
        _verify_signature(key["public_der_hex"],envelope["signatures"][role],signing_bytes(expected))
    return identity(envelope)


def artifact(kind,seal_sha256,created_utc,payload):
    """Convenience for building a synthetic evidence item, not an attestation."""
    content={"kind":kind,"seal_sha256":seal_sha256,"created_utc":created_utc,"payload":payload}
    return {**content,"artifact_sha256":identity(content)}


def _scenario(row,seal,context):
    _keys(row,("name","trades","net_r","lower_total_r","adjusted_p","max_drawdown_r",
               "unresolved","folds","benchmark_net_r","benchmark_delta_r","paired_delta_r"))
    trades=_integer(row["trades"])
    total,lower,p,drawdown=map(_ratio,(row["net_r"],row["lower_total_r"],
                                      row["adjusted_p"],row["max_drawdown_r"]))
    unresolved=_integer(row["unresolved"])
    if not 0<=p<=1 or drawdown<0:
        raise ContractError("invalid probabilistic or drawdown receipt")
    if lower>total:
        raise ContractError("inconsistent fixture lower bound")
    folds=row["folds"]
    if type(folds) is not list or not 1<=len(folds)<=MAX_FOLDS:
        raise ContractError("invalid fixture fold set")
    lo,hi=_interval(seal["development_start"],seal["development_end_exclusive"])
    last=None
    years=set()
    trade_count=0
    subtotal=Fraction(0)
    nonpositive=False
    for idx,fold in enumerate(folds,1):
        _keys(fold,("id","start","end_exclusive","trades","net_r"))
        if _integer(fold["id"],1,MAX_FOLDS)!=idx:
            raise ContractError("fold identity or ordering mismatch")
        a,b=_interval(fold["start"],fold["end_exclusive"])
        if not lo<=a<b<=hi or (last is not None and a<=last):
            raise ContractError("fold overlap, no intervening gap, or outside seal")
        # Fixture folds must be inside one year, with nonempty observations.
        if a.year!=(b-timedelta(days=1)).year:
            raise ContractError("fixture fold must be year-local")
        last=b
        years.add(a.year)
        trade_count+=_integer(fold["trades"],1)
        result=_ratio(fold["net_r"])
        subtotal+=result
        nonpositive|=result<=0
    if trade_count!=trades or subtotal!=total:
        raise ContractError("fold totals do not reconcile")
    benchmark=_ratio(row["benchmark_net_r"])
    delta=_ratio(row["benchmark_delta_r"])
    if delta!=total-benchmark:
        raise ContractError("benchmark delta mismatch")
    paired=None
    if context:
        paired=_ratio(row["paired_delta_r"])
        if paired!=delta:
            raise ContractError("paired context delta mismatch")
    elif row["paired_delta_r"] is not None:
        raise ContractError("unexpected context comparison in non-context seal")
    problems=[]
    if trades<MIN_TRADES or len(folds)<MIN_FOLDS or len(years)<MIN_YEARS:
        problems.append("insufficient_sample")
    if total<=0 or lower<=0 or p>FAMILY_ALPHA or nonpositive:
        problems.append("negative_or_inconclusive")
    if delta<=0:
        problems.append("no_benchmark_edge")
    if drawdown>MAX_DRAWDOWN_R:
        problems.append("drawdown_limit")
    if unresolved:
        problems.append("unresolved_exposure")
    if context and paired<=0:
        problems.append("no_incremental_context_edge")
    return tuple(row["name"]+":"+issue for issue in problems)


def _packet(packet,seal,seal_sha,freeze_sha,reviewed):
    _keys(packet,("schema","synthetic_only","seal_sha256","freeze_sha256",
                  "run_started_utc","run_finished_utc","artifacts"))
    if (packet["schema"]!=PROTOCOL or packet["synthetic_only"] is not True
            or packet["seal_sha256"]!=seal_sha or packet["freeze_sha256"]!=freeze_sha):
        raise ContractError("packet binding mismatch")
    start,finish=_utc(packet["run_started_utc"]),_utc(packet["run_finished_utc"])
    if not _utc(seal["frozen_utc"])<start<finish<=reviewed:
        raise ContractError("invalid freeze/run/review chronology")
    context=seal["candidate"]["context_mode"]=="majority"
    checks=dict(CHECKS)
    if context:
        checks["context"]=CONTEXT_CHECKS
    artifacts=packet["artifacts"]
    if type(artifacts) is not list or len(artifacts)!=len(checks):
        raise ContractError("missing or unexpected evidence kind")
    seen=set()
    problems=[]
    for item in artifacts:
        _keys(item,EVIDENCE_FIELDS)
        kind=item["kind"]
        if type(kind) is not str or kind not in checks or kind in seen:
            raise ContractError("unknown or duplicate evidence kind")
        seen.add(kind)
        if item["seal_sha256"]!=seal_sha or not finish<=_utc(item["created_utc"])<=reviewed:
            raise ContractError("evidence seal or chronology mismatch")
        body={k:v for k,v in item.items() if k!="artifact_sha256"}
        payload=item["payload"]
        fields=("checks","scenarios") if kind=="statistics" else ("checks",)
        _keys(payload,fields)
        _keys(payload["checks"],checks[kind])
        for name,value in payload["checks"].items():
            if type(value) is not bool:
                raise ContractError("typed evidence check required")
            if value is not True:
                problems.append(kind+":"+name+":unverified")
        if kind=="statistics":
            rows=payload["scenarios"]
            if type(rows) is not list or len(rows)!=len(SCENARIOS):
                raise ContractError("missing scenario receipts")
            for expected,row in zip(SCENARIOS,rows,strict=True):
                if type(row) is not dict or row.get("name")!=expected:
                    raise ContractError("scenario identity or ordering mismatch")
                problems.extend(_scenario(row,seal,context))
        if identity(body)!=_hex(item["artifact_sha256"]):
            raise ContractError("artifact digest mismatch")
    return tuple(sorted(problems)),start


def assess_fixture(*,seal,trust,freeze,packet,review,expected_freeze_sha256,
                   expected_trust_sha256,now_utc):
    """Read-only fail-closed contract check, with zero authorization effect.

    The expected trust and freeze hashes are externally retained fixture
    anchors supplied by the caller; this function cannot authenticate their
    custody. No proof is loaded from a path and no order or holdout action
    can follow this result.
    """
    seal_sha=packet_sha=None
    try:
        seal,trust,freeze,packet,review=(_snapshot(v) for v in (seal,trust,freeze,packet,review))
        now=_utc(now_utc)
        seal_sha=validate_seal(seal)
        trust_sha=_validate_trust(trust)
        if trust_sha!=_hex(expected_trust_sha256):
            raise ContractError("external trust checkpoint mismatch")
        _keys(freeze,("claims","signatures"))
        f=freeze["claims"]
        _keys(f,("schema","phase","synthetic_only","seal_sha256","trust_sha256",
                 "issued_utc","expires_utc","disposition"))
        expected=freeze_claims(seal,trust,issued_utc=f["issued_utc"],expires_utc=f["expires_utc"])
        freeze_sha=_verify_envelope(freeze,expected,trust)
        if freeze_sha!=_hex(expected_freeze_sha256):
            raise ContractError("external freeze checkpoint mismatch")
        _keys(review,("claims","signatures"))
        r=review["claims"]
        _keys(r,("schema","phase","synthetic_only","seal_sha256","trust_sha256","freeze_sha256",
                 "packet_sha256","issued_utc","expires_utc","disposition"))
        reviewed,_=_window(r["issued_utc"],r["expires_utc"],now)
        problems,started=_packet(packet,seal,seal_sha,freeze_sha,reviewed)
        _window(f["issued_utc"],f["expires_utc"],started)
        packet_sha=identity(packet)
        expected=review_claims(seal,trust,freeze_sha,packet_sha,
                               issued_utc=r["issued_utc"],expires_utc=r["expires_utc"])
        _verify_envelope(review,expected,trust)
        if problems:
            return AcceptanceDecision("blocked",problems,seal_sha,packet_sha)
        return AcceptanceDecision("fixture_criteria_met",(),seal_sha,packet_sha,True)
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,RuntimeError,OSError,
            subprocess.SubprocessError) as exc:
        # No input text, signature material or untrusted artifact is echoed.
        reason=str(exc) if type(exc) is ContractError else "unverified_fixture_evidence"
        # Public diagnostics are fixed-code errors only. Arbitrary provider
        # values never become a reason string.
        if len(reason)>100 or "\n" in reason:
            reason="unverified_fixture_evidence"
        return AcceptanceDecision("blocked",(reason,),seal_sha,packet_sha)
