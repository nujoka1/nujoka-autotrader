"""AT-M007: dedicated, bounded synthetic loss journal; no broker authority.

A cooperative owner lock and fsync'ed append-only records provide local
integrity. Recovery requires an externally retained exact checkpoint.
Fixture HMAC approval is not production signing or independent custody.
"""
from dataclasses import asdict, dataclass, field
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
import fcntl
import hmac
import json
import os
from pathlib import Path
import re
import stat

from .calendar_qualification import canonical
from .momentum_pullback import START_MS, END_MS
from .pullback_execution import CompletedTrade, Position, PRICE_SCALE, RISK_POLICY
from .sizing import exact, decimal_exact
from .stressed_sizing import CostEnvelope

PROTOCOL = "pullback_loss_journal_fixture_v1"
MODES = ("count_only", "two_loss_latch")
LOSS_LIMIT = 2
MAX_EVENTS = 10_000
MAX_RECORD_BYTES = 16_384
ZERO_HASH = "0"*64


def _token(v):
    return type(v) is str and re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}",v) is not None


def _digest(v):
    return type(v) is str and re.fullmatch(r"[0-9a-f]{64}",v) is not None


def _time(v):
    if type(v) is not int or not START_MS <= v < END_MS:
        raise ValueError("explicit development timestamp required")
    return v


def _hash(v):
    return sha256(canonical(v)).hexdigest()


def _decimal(v):
    return str(decimal_exact(exact(v)))


def _number(v):
    if type(v) is not str or len(v)>300:
        raise ValueError("invalid decimal encoding")
    try:
        value=exact(D(v))
    except (ArithmeticError,ValueError) as exc:
        raise ValueError("invalid decimal encoding") from exc
    if str(decimal_exact(value))!=v:
        raise ValueError("noncanonical decimal")
    return value


def _position_hash(p):
    def convert(value):
        if type(value) is D:
            return _decimal(value)
        if type(value) is dict:
            return {k:convert(v) for k,v in value.items()}
        if type(value) in (tuple,list):
            return [convert(v) for v in value]
        return value
    return _hash(convert(asdict(p)))


@dataclass(frozen=True)
class Checkpoint:
    sequence: int
    head_sha256: str


@dataclass(frozen=True)
class LossSnapshot:
    checkpoint: Checkpoint
    journal_id: str
    scope_sha256: str
    mode: str
    consecutive_losses: int
    loss_latched: bool
    restart_hold: bool
    active_case_id: str | None
    closed_count: int
    last_ms: int

    @property
    def trading_authorized(self):
        return False

    @property
    def entry_blocker(self):
        if self.active_case_id is not None:
            return "unresolved_reservation"
        if self.restart_hold:
            return "restart_or_reconciliation_hold"
        if self.loss_latched:
            return "consecutive_loss_latch"
        return None


@dataclass(frozen=True)
class ResetPermit:
    """Externally supplied synthetic approval; signature binds flat proof."""
    journal_id: str
    checkpoint_sequence: int
    checkpoint_sha256: str
    action: str
    authorization_id: str
    reviewer_id: str
    issued_ms: int
    flat_observed_ms: int
    long_units: int
    short_units: int
    pending_orders: int
    complete: bool
    flat_receipt_sha256: str
    signature: str


def _permit_message(permit):
    value=asdict(permit)
    del value["signature"]
    return canonical(value)


@dataclass
class _State:
    checkpoint: Checkpoint = Checkpoint(0,ZERO_HASH)
    last_ms: int = -1
    streak: int = 0
    latched: bool = False
    hold: bool = False
    active: dict | None = None
    reserved: set = field(default_factory=set)
    closed: dict = field(default_factory=dict)
    approvals: set = field(default_factory=set)


def _reservation(case_id,p,costs):
    if (not _token(case_id) or type(p) is not Position
            or type(costs) is not CostEnvelope or p.sizing.risk.allowed is not True
            or p.units!=p.sizing.risk.units):
        raise ValueError("typed sized synthetic reservation required")
    units=exact(p.units)
    data={"case_id":case_id,"position_sha256":_position_hash(p),
          "entry_ms":p.entry_ms,"entry_points":p.entry_points,"side":p.setup.side,
          "units":_decimal(p.units),
          "commission":str(decimal_exact(units*F(costs.commission_points,PRICE_SCALE)
                                         +exact(costs.fixed_commission_usd))),
          "financing":str(decimal_exact(units*F(costs.financing_debit_points,PRICE_SCALE)
                                        +exact(costs.fixed_financing_usd)))}
    _validate_reservation(data)
    return data


def _validate_reservation(d):
    if (type(d) is not dict or set(d)!={"case_id","position_sha256","entry_ms",
            "entry_points","side","units","commission","financing"}
            or not _token(d["case_id"]) or not _digest(d["position_sha256"])
            or type(d["entry_points"]) is not int or d["entry_points"]<=0
            or type(d["side"]) is not int or d["side"] not in (-1,1)
            or _number(d["units"])<=0 or min(_number(d["commission"]),_number(d["financing"]))<0):
        raise ValueError("invalid reservation")
    _time(d["entry_ms"])


def _outcome(case_id,trade):
    if not _token(case_id) or type(trade) is not CompletedTrade:
        raise ValueError("typed completed synthetic trade required")
    return {"case_id":case_id,"position_sha256":_position_hash(trade.position),
            "exit_ms":trade.exit_ms,"exit_points":trade.exit_points,"reason":trade.reason,
            "gross":_decimal(trade.gross_usd),"commission":_decimal(trade.commission_usd),
            "financing":_decimal(trade.financing_debit_usd),"net":_decimal(trade.net_usd)}


def _validate_close(d,active,now):
    if (type(d) is not dict or set(d)!={"case_id","position_sha256","exit_ms","exit_points",
                                      "reason","gross","commission","financing","net"}
            or active is None or d["case_id"]!=active["case_id"]
            or d["position_sha256"]!=active["position_sha256"]
            or type(d["exit_points"]) is not int or d["exit_points"]<=0
            or d["reason"] not in ("stop","target","time","m5_momentum_loss",
                                   "quote_discontinuity","missing_m1_gap")
            or not active["entry_ms"]<_time(d["exit_ms"])<=now):
        raise ValueError("unmatched or invalid close")
    gross=_number(active["units"])*F(active["side"]*(d["exit_points"]-active["entry_points"]),PRICE_SCALE)
    commission,financing=_number(d["commission"]),_number(d["financing"])
    if (gross!=_number(d["gross"]) or commission!=_number(active["commission"])
            or financing!=_number(active["financing"])
            or gross-commission-financing!=_number(d["net"])):
        raise ValueError("close accounting mismatch")


class LossJournal:
    """Isolated append-only fixture directory. Hold owner lock until close.

    Recovery is restart-held; the caller must retain a checkpoint independently.
    A partially written event is a hard blocker, never silently truncated.
    """
    def __init__(self, directory, *, journal_id, scope_sha256, mode, reset_key,
                 now_ms, recover=False, expected_checkpoint=None):
        _time(now_ms)
        if (not _token(journal_id) or not _digest(scope_sha256) or type(mode) is not str or mode not in MODES
                or type(reset_key) is not bytes or len(reset_key)<32
                or type(recover) is not bool
                or (recover and (type(expected_checkpoint) is not Checkpoint
                                 or type(expected_checkpoint.sequence) is not int
                                 or not 1<=expected_checkpoint.sequence<=MAX_EVENTS
                                 or not _digest(expected_checkpoint.head_sha256)))
                or (not recover and expected_checkpoint is not None)):
            raise ValueError("invalid fixture journal context")
        root=Path(directory).absolute()
        if root.name!="pullback-loss-fixture" or root.resolve()!=root:
            raise ValueError("explicit dedicated nonsymlink fixture directory required")
        self._root,self._key,self._fd=root,reset_key,None
        self._genesis={"protocol":PROTOCOL,"journal_id":journal_id,"scope_sha256":scope_sha256,
                       "mode":mode,"loss_limit":LOSS_LIMIT,
                       "reset_verifier_sha256":sha256(reset_key).hexdigest()}
        self._faulted=False
        if not recover:
            root.mkdir(mode=0o700)
            self._sync_dir(root.parent)
        elif not root.is_dir():
            raise ValueError("existing dedicated journal required")
        try:
            opening_root=root.lstat()
            if not stat.S_ISDIR(opening_root.st_mode):
                raise ValueError("invalid fixture journal directory")
            self._opened_root_identity=(opening_root.st_dev,opening_root.st_ino)
            flags=os.O_RDWR|os.O_NOFOLLOW
            if not recover:
                flags|=os.O_CREAT|os.O_EXCL
            self._fd=os.open(root/"owner.lock",flags,0o600)
            meta=os.fstat(self._fd)
            if not stat.S_ISREG(meta.st_mode) or meta.st_nlink!=1:
                raise ValueError("invalid journal owner lock")
            fcntl.flock(self._fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self._state=self._replay()
            if recover:
                if (self._state.checkpoint.sequence==0
                        or self._state.checkpoint!=expected_checkpoint):
                    raise ValueError("external checkpoint mismatch")
                self._append("restart",now_ms,{})
            else:
                if self._state.checkpoint.sequence:
                    raise ValueError("fresh journal required")
                self._append("genesis",now_ms,self._genesis)
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _sync_dir(path):
        fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _check_open(self):
        if self._fd is None or self._faulted:
            raise ValueError("journal unavailable or faulted")

    def _permit(self,s,p,now):
        if type(p) is not dict or set(p)!=set(ResetPermit.__dataclass_fields__):
            raise ValueError("invalid reset permit")
        permit=ResetPermit(**p)
        if (permit.journal_id!=self._genesis["journal_id"]
                or type(permit.checkpoint_sequence) is not int
                or permit.checkpoint_sequence!=s.checkpoint.sequence
                or permit.checkpoint_sha256!=s.checkpoint.head_sha256
                or not _token(permit.authorization_id) or permit.authorization_id in s.approvals
                or not _token(permit.reviewer_id) or not _digest(permit.flat_receipt_sha256)
                or not _digest(permit.signature)
                or not s.last_ms<=_time(permit.flat_observed_ms)<=_time(permit.issued_ms)<=now
                or now-permit.flat_observed_ms>RISK_POLICY.max_age_ms
                or permit.complete is not True
                or any(type(v) is not int or v!=0 for v in
                       (permit.long_units,permit.short_units,permit.pending_orders))
                or s.active is not None):
            raise ValueError("reset is not checkpoint-bound, fresh and reconciled flat")
        expected=hmac.new(self._key,_permit_message(permit),sha256).hexdigest()
        if not hmac.compare_digest(expected,permit.signature):
            raise ValueError("invalid fixture approval signature")
        if permit.action=="resume" and s.hold:
            s.hold=False  # cannot clear loss latch or streak
        elif permit.action=="reset_loss" and s.latched:
            s.streak,s.latched=0,False  # cannot clear independent restart hold
        else:
            raise ValueError("reset action does not match state")
        s.approvals.add(permit.authorization_id)

    def _apply(self,s,kind,now,p):
        _time(now)
        if now<s.last_ms:
            raise ValueError("journal chronology regression")
        if s.checkpoint.sequence==0:
            if kind!="genesis" or p!=self._genesis:
                raise ValueError("journal scope or policy mismatch")
        elif kind=="reserve":
            _validate_reservation(p)
            if (s.active is not None or s.hold or s.latched or p["case_id"] in s.reserved
                    or p["entry_ms"]!=now):
                raise ValueError("reservation denied")
            s.active=p
            s.reserved.add(p["case_id"])
        elif kind=="close":
            _validate_close(p,s.active,now)
            if p["case_id"] in s.closed:
                raise ValueError("duplicate close record")
            net=_number(p["net"])
            if net<0:
                s.streak+=1
            elif net>0 and not s.latched:
                s.streak=0
            # Exactly flat is not a win and does not reset a prior streak.
            if self._genesis["mode"]=="two_loss_latch" and s.streak>=LOSS_LIMIT:
                s.latched=True
            s.closed[p["case_id"]]=p
            s.active=None
        elif kind=="restart" and p=={}:
            s.hold=True
        elif kind=="fault" and type(p) is dict and set(p)=={"case_id"} and _token(p["case_id"]):
            s.hold=True
        elif kind=="permit":
            self._permit(s,p,now)
        else:
            raise ValueError("unknown or malformed journal event")
        s.last_ms=now

    def _replay(self):
        entries=sorted(p for p in self._root.iterdir() if p.name!="owner.lock")
        if len(entries)>MAX_EVENTS:
            raise ValueError("journal record limit")
        s=_State()
        for i,path in enumerate(entries,1):
            if path.name!=f"{i:08d}.json":
                raise ValueError("journal sequence mismatch")
            fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,"rb") as stream:
                meta=os.fstat(stream.fileno())
                if not stat.S_ISREG(meta.st_mode) or meta.st_nlink!=1:
                    raise ValueError("invalid record file")
                raw=stream.read(MAX_RECORD_BYTES+1)
            if len(raw)>MAX_RECORD_BYTES:
                raise ValueError("oversized journal record")
            row=json.loads(raw)
            if (type(row) is not dict or set(row)!={"seq","previous","kind","asof_ms","payload","sha256"}
                    or type(row["seq"]) is not int or row["seq"]!=i
                    or row["previous"]!=s.checkpoint.head_sha256 or canonical(row)!=raw):
                raise ValueError("journal format or chain mismatch")
            digest=row.pop("sha256")
            if not _digest(digest) or _hash(row)!=digest:
                raise ValueError("journal record hash mismatch")
            self._apply(s,row["kind"],row["asof_ms"],row["payload"])
            s.checkpoint=Checkpoint(i,digest)
        return s

    def _verified(self):
        self._check_open()
        try:
            s=self._replay()
            if s.checkpoint!=self._state.checkpoint:
                raise ValueError("journal changed outside owner")
            return s
        except Exception:
            self._faulted=True
            raise

    def _append(self,kind,now,p):
        s=self._verified()
        if s.checkpoint.sequence>=MAX_EVENTS:
            self._faulted=True
            raise ValueError("journal record limit")
        self._apply(s,kind,now,p)
        row={"seq":s.checkpoint.sequence+1,"previous":s.checkpoint.head_sha256,
             "kind":kind,"asof_ms":now,"payload":p}
        digest=_hash(row)
        row["sha256"]=digest
        raw=canonical(row)
        if len(raw)>MAX_RECORD_BYTES:
            raise ValueError("oversized journal event")
        path=self._root/f"{row['seq']:08d}.json"
        try:
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            self._sync_dir(self._root)
        except BaseException:
            self._faulted=True
            raise
        s.checkpoint=Checkpoint(row["seq"],digest)
        self._state=s
        return s.checkpoint

    def snapshot(self):
        self._check_open()
        s=self._state
        return LossSnapshot(s.checkpoint,self._genesis["journal_id"],self._genesis["scope_sha256"],
                            self._genesis["mode"],s.streak,s.latched,s.hold,
                            s.active["case_id"] if s.active else None,len(s.closed),s.last_ms)

    def storage_identity(self):
        """Bind the opened directory, held owner lock and verified record chain.

        Replays current records and faults this open journal on replay mismatch.
        For the cooperative local fixture model, not independent custody or
        protection against a privileged/same-UID actor changing storage.
        """
        self._check_open()
        if self._root.resolve()!=self._root:
            raise ValueError("journal path changed or linked")
        fd=os.open(self._root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
        try:
            root=os.fstat(fd)
            held=os.fstat(self._fd)
            named=os.stat("owner.lock",dir_fd=fd,follow_symlinks=False)
            if ((root.st_dev,root.st_ino)!=self._opened_root_identity
                    or root.st_uid!=os.geteuid() or stat.S_IMODE(root.st_mode)!=0o700
                    or not stat.S_ISREG(held.st_mode) or held.st_nlink!=1
                    or held.st_uid!=os.geteuid() or stat.S_IMODE(held.st_mode)!=0o600
                    or not stat.S_ISREG(named.st_mode) or named.st_nlink!=1
                    or (named.st_dev,named.st_ino)!=(held.st_dev,held.st_ino)):
                raise ValueError("journal directory or held owner lock changed")
            self._verified()  # replay records; the cached snapshot alone is not evidence
            return {"path":str(self._root),"device":root.st_dev,"inode":root.st_ino,
                    "owner_lock_device":held.st_dev,"owner_lock_inode":held.st_ino}
        finally:
            os.close(fd)

    def entry_blocker(self,case_id,now_ms):
        s=self.snapshot()
        if not _token(case_id) or _time(now_ms)<s.last_ms:
            return "invalid_case_or_clock"
        if case_id in self._state.reserved:
            return "duplicate_case"
        return s.entry_blocker

    def reserve(self,case_id,position,costs):
        p=_reservation(case_id,position,costs)
        reason=self.entry_blocker(case_id,position.entry_ms)
        if reason:
            raise ValueError(reason)
        return self._append("reserve",position.entry_ms,p)

    def record_close(self,case_id,trade,*,available_ms):
        _time(available_ms)
        s=self._verified()
        if available_ms<s.last_ms:
            raise ValueError("close availability regression")
        try:
            p=_outcome(case_id,trade)
        except (ValueError,TypeError,ArithmeticError):
            if _token(case_id):
                self._append("fault",available_ms,{"case_id":case_id})
            raise
        if available_ms<trade.exit_ms:
            raise ValueError("close availability regression")
        if case_id in s.closed and s.closed[case_id]==p:
            return s.checkpoint  # idempotent exact retransmission
        try:
            _validate_close(p,s.active,available_ms)
        except (ValueError,TypeError,ArithmeticError):
            self._append("fault",available_ms,{"case_id":case_id})
            raise
        return self._append("close",available_ms,p)

    def apply_permit(self,permit,*,now_ms):
        if type(permit) is not ResetPermit:
            raise ValueError("explicit signed fixture permit required")
        return self._append("permit",now_ms,asdict(permit))

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd=None

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()
