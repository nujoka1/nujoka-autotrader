"""Local synthetic pre-fill denial evidence, never an admission or retry ledger."""
import hashlib
import json
import os
import stat
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from .pullback_loss_journal import _digest, _token
from .pullback_supervised import DenyOnlySupervisedPullbackCase
from .supervisor_channel import ProbeResult

PROTOCOL = "pullback_denial_receipt_v2"
LIMIT = 4096


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _identity(case_id, policy):
    if not _token(case_id) or not _digest(policy):
        raise ValueError("invalid denial identity")
    return {"protocol": PROTOCOL, "case_id": case_id, "policy_sha256": policy,
            "trading_authorized": False, "positive_admission": False,
            "retry_authorized": False, "order_state": "no_order_created"}


@contextmanager
def _directory(path, *, parent=None):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                 dir_fd=parent)
    try:
        s = os.fstat(fd)
        if s.st_uid != os.geteuid() or stat.S_IMODE(s.st_mode) != 0o700:
            raise ValueError("private owner directory required")
        yield fd
    finally:
        os.close(fd)


def _write(fd, name, record):
    raw = _encode(record)
    if len(raw) > LIMIT:
        raise ValueError("denial receipt too large")
    handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                     | os.O_CLOEXEC, 0o600, dir_fd=fd)
    with os.fdopen(handle, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.fsync(fd)


def _read(fd, name, *, expected=None):
    handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                     | os.O_CLOEXEC, dir_fd=fd)
    with os.fdopen(handle, "rb") as stream:
        s = os.fstat(stream.fileno())
        if (not stat.S_ISREG(s.st_mode) or s.st_nlink != 1
                or s.st_uid != os.geteuid() or stat.S_IMODE(s.st_mode) != 0o600):
            raise ValueError("invalid receipt inode")
        raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("denial receipt too large")
        value = json.loads(raw)
        if _encode(value) != raw:
            raise ValueError("noncanonical receipt")
        if expected is not None:
            if raw != _encode(expected):
                raise ValueError("conflicting denial receipt")
            # An exact duplicate acknowledges the existing inode, not a new event.
            os.fsync(stream.fileno())
    if expected is not None:
        os.fsync(fd)
    return value


def _probe(probe):
    if (type(probe) is not ProbeResult or type(probe.reachable) is not bool
            or type(probe.healthy) is not bool or probe.healthy and not probe.reachable
            or type(probe.reason) is not str or not 1 <= len(probe.reason) <= 128):
        raise ValueError("invalid probe")
    return {"reachable": probe.reachable, "healthy": probe.healthy, "reason": probe.reason}


def _entry(identity):
    return {**identity, "state": "blocked_before_supervisor_evidence"}


def _final(identity, probe):
    return {**identity, "state": "rejected_by_supervisor", "reason": "supervisor_deny_only",
            "begin_sha256": hashlib.sha256(_encode(_entry(identity))).hexdigest(),
            "probe": _probe(probe)}


@dataclass(frozen=True)
class DenialRecovery:
    status: str

    @property
    def retry_authorized(self):
        return False

    @property
    def trading_authorized(self):
        return False


class DenialStore:
    """One exclusive directory per case; no deletion, reset or automatic retry.

    Root must already exist as a private directory on a trusted local filesystem.
    Same-UID mutation and deletion of the entire store are outside this model.
    """
    def __init__(self, root):
        self.root = Path(root)

    @contextmanager
    def begin(self, case_id, policy):
        identity = _identity(case_id, policy)
        name = hashlib.sha256(case_id.encode()).hexdigest()
        with _directory(self.root) as parent:
            # The directory itself is a permanent claim, even if a crash occurs
            # before the begin receipt. Existing or ambiguous claims never resume.
            os.mkdir(name, 0o700, dir_fd=parent)
            os.fsync(parent)
            with _directory(name, parent=parent) as fd:
                _write(fd, "begin.json", _entry(identity))
                active = True
                def finish(probe):
                    if not active:
                        raise ValueError("claim context closed")
                    record = _final(identity, probe)
                    try:
                        _write(fd, "denied.json", record)
                    except FileExistsError:
                        _read(fd, "denied.json", expected=record)
                try:
                    yield finish
                finally:
                    active = False

    def confirm_denial(self, case_id, policy, probe):
        """Idempotently confirm an identical existing final receipt after restart.

        Does not create or complete a missing record, retry a probe, change any
        bytes, or authorize execution. Caller must supply exact original evidence.
        """
        identity = _identity(case_id, policy)
        record = _final(identity, probe)
        name = hashlib.sha256(case_id.encode()).hexdigest()
        with _directory(self.root) as parent:
            with _directory(name, parent=parent) as fd:
                if set(os.listdir(fd)) != {"begin.json", "denied.json"}:
                    raise ValueError("complete denial receipts required")
                _read(fd, "begin.json", expected=_entry(identity))
                _read(fd, "denied.json", expected=record)
            os.fsync(parent)
        return DenialRecovery("DENIED_RECORDED")

    def recover(self, case_id, policy):
        """Read-only classification. Missing evidence is NOT a fresh permit."""
        try:
            identity = _identity(case_id, policy)
            name = hashlib.sha256(case_id.encode()).hexdigest()
            with _directory(self.root) as parent:
                with _directory(name, parent=parent) as fd:
                    files = set(os.listdir(fd))
                    if files not in ({"begin.json"}, {"begin.json", "denied.json"}):
                        raise ValueError("ambiguous claim contents")
                    if _encode(_read(fd, "begin.json")) != _encode(_entry(identity)):
                        raise ValueError("begin binding mismatch")
                    if files == {"begin.json"}:
                        return DenialRecovery("INTERRUPTED_BLOCKED")
                    final = _read(fd, "denied.json")
                    probe = ProbeResult(**final["probe"])
                    if _encode(final) != _encode(_final(identity, probe)):
                        raise ValueError("denial binding mismatch")
                    return DenialRecovery("DENIED_RECORDED")
        except (OSError, ValueError, TypeError, KeyError, RecursionError, AttributeError):
            return DenialRecovery("MISSING_OR_AMBIGUOUS_BLOCKED")


class PersistentDenyOnlyPullbackCase(DenyOnlySupervisedPullbackCase):
    """Opt-in synthetic boundary: claim durably before any supervisor challenge."""
    def __init__(self, *args, denial_store, **kwargs):
        if type(denial_store) is not DenialStore:
            raise ValueError("explicit denial store required")
        self._denial_store = denial_store
        super().__init__(*args, **kwargs)

    def report(self):
        base = super().report()
        policy = hashlib.sha256(_encode({"protocol": PROTOCOL,
                                        "input_policy_sha256": base.policy_sha256,
                                        "positive_admission": False})).hexdigest()
        return replace(base, policy_sha256=policy)

    def _before_fill(self, position):
        identity = self.report().policy_sha256
        try:
            with self._denial_store.begin(self._case_id, identity) as finish:
                super()._before_fill(position)
                finish(self._supervisor_probe)
        except Exception:
            self._reject("denial_evidence_unavailable")
        return False
