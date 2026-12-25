"""Linux synthetic snapshot staging. Never reads caller-supplied source files.

Synthetic staging and publication only; no restart recovery or custody authority.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import stat
import tempfile

from .development_boundary import parse_month
from .snapshot_lifecycle import Lifecycle, State
from .snapshot_plan import SnapshotPlan

_LOCK = 'writer.lock'
_STAGE = 'stage'
_PLAN = 'plan.json'
_RESERVE_BYTES = 1024 * 1024
_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_READ_FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
_NEW_FILE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC


def fixture_bytes(month):
    """Generate a small, deterministic, explicitly synthetic artifact."""
    parse_month(month)
    return ('AUTOTRADER SYNTHETIC SNAPSHOT FIXTURE v1:' + month + '\n').encode('ascii')


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _identity(info):
    return info.st_dev, info.st_ino


def _signature(info):
    return (_identity(info), info.st_mode, info.st_uid, info.st_gid, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _private_directory(info):
    if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
            or info.st_uid != os.geteuid()):
        raise ValueError('expected an owner-only directory')


def _private_file(info, mode):
    if (not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != mode
            or info.st_uid != os.geteuid() or info.st_nlink != 1):
        raise ValueError('expected an owner-only regular single-link file')


def _named_stat(directory, name):
    return os.stat(name, dir_fd=directory, follow_symlinks=False)


def _assert_named_directory(parent, name, directory):
    current = os.fstat(directory)
    named = _named_stat(parent, name)
    _private_directory(current)
    _private_directory(named)
    if _identity(current) != _identity(named):
        raise ValueError('staging directory identity changed')


def _available(directory):
    info = os.fstatvfs(directory)
    return info.f_bavail * info.f_frsize


def _write_new(directory, name, payload):
    """Exclusive creation; preserve partial output on any failure."""
    fd = os.open(name, _NEW_FILE, 0o600, dir_fd=directory)
    try:
        _private_file(os.fstat(fd), 0o600)
        offset = 0
        while offset < len(payload):
            count = os.write(fd, payload[offset:])
            if count <= 0:
                raise OSError('zero-progress fixture write')
            offset += count
        os.fchmod(fd, 0o400)
        _private_file(os.fstat(fd), 0o400)
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_verified(directory, name, expected):
    """Bounded readback of a known fixture artifact; reject aliases and changes."""
    named = _named_stat(directory, name)
    _private_file(named, 0o400)
    if named.st_size != len(expected):
        raise ValueError('unexpected staged file size')
    fd = os.open(name, _READ_FILE, dir_fd=directory)
    try:
        before = os.fstat(fd)
        _private_file(before, 0o400)
        if _signature(before) != _signature(named):
            raise ValueError('staged file changed before read')
        data = bytearray()
        while len(data) <= len(expected):
            part = os.read(fd, len(expected) + 1 - len(data))
            if not part:
                break
            data.extend(part)
        after = os.fstat(fd)
        if (_signature(before) != _signature(after)
                or _signature(before) != _signature(_named_stat(directory, name))):
            raise ValueError('staged file changed during read')
        if data != expected:
            raise ValueError('staged fixture content differs')
        return _sha(data), len(data), _signature(after)
    finally:
        os.close(fd)


class SyntheticWorkspace:
    """A fresh private /tmp workspace, anchored by its original directory fd.

    A live handle is required; no arbitrary-root or reopen API is provided.
    Closing releases the descriptor, not the workspace or its persistent lock.
    Interrupted output is retained for inspection; never reused automatically.
    Same-UID adversaries and hostile filesystems are not a security boundary.
    """
    def __init__(self):
        self._staged = None
        self._publication_attempted = False
        self._path = Path(tempfile.mkdtemp(prefix='autotrader-snapshot-fixture-', dir='/tmp'))
        self._fd = os.open(self._path, _DIRECTORY)
        try:
            info = os.fstat(self._fd)
            _private_directory(info)
            self._identity = _identity(info)
            lock_fd = os.open(_LOCK, _NEW_FILE, 0o600, dir_fd=self._fd)
            try:
                lock_info = os.fstat(lock_fd)
                _private_file(lock_info, 0o600)
                self._lock_identity = _identity(lock_info)
                os.fsync(lock_fd)
            finally:
                os.close(lock_fd)
            os.fsync(self._fd)
        except BaseException:
            self.close()
            raise

    @property
    def path(self):
        return self._path

    def __enter__(self):
        self._assert_root()
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)

    def _assert_root(self):
        if self._fd is None:
            raise ValueError('workspace is closed')
        info = os.fstat(self._fd)
        _private_directory(info)
        if _identity(info) != self._identity:
            raise ValueError('workspace descriptor identity changed')
        named = self._path.lstat()
        _private_directory(named)
        if _identity(named) != self._identity:
            raise ValueError('workspace path identity changed')

    def _assert_lock(self, fd):
        info = os.fstat(fd)
        named = _named_stat(self._fd, _LOCK)
        _private_file(info, 0o600)
        _private_file(named, 0o600)
        if (_identity(info) != self._lock_identity
                or _identity(named) != self._lock_identity):
            raise ValueError('writer lock identity changed')

    @contextmanager
    def _writer(self):
        self._assert_root()
        # Do not create a missing/replaced guard on a retry. The original
        # persistent inode must survive and remain uniquely bound.
        named = _named_stat(self._fd, _LOCK)
        _private_file(named, 0o600)
        if _identity(named) != self._lock_identity:
            raise ValueError('writer lock identity changed')
        fd = os.open(_LOCK, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                     dir_fd=self._fd)
        try:
            self._assert_lock(fd)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._assert_root()
            self._assert_lock(fd)
            yield fd
        finally:
            os.close(fd)

    def stage(self, plan):
        """Create, verify and retain synthetic staging; never physically publish.

        Returns a logical VERIFIED Lifecycle on success. Raises on any failure,
        leaving any partially created stage untouched and unavailable for retry.
        """
        if type(plan) is not SnapshotPlan:
            raise ValueError('expected a frozen synthetic plan')
        record = Lifecycle.begin(plan)
        if record.state is not State.PLANNED:
            raise ValueError('invalid synthetic plan')
        # Freeze and validate all expected bytes before any stage creation.
        # Only our generated fixtures are accepted, not caller data or paths.
        payloads = []
        for entry in plan.inventory:
            payload = fixture_bytes(entry.month)
            if (len(payload), _sha(payload)) != (entry.expected_bytes, entry.expected_sha256):
                raise ValueError('plan does not describe the synthetic fixture')
            payloads.append((entry, payload))
        plan_bytes = (plan.canonical() + '\n').encode('utf-8')
        needed = len(plan_bytes) + sum(len(data) for _, data in payloads) + _RESERVE_BYTES

        with self._writer() as lock_fd:
            if set(os.listdir(self._fd)) != {_LOCK}:
                raise FileExistsError('workspace contains existing or unexpected staging output')
            if _available(self._fd) < needed:
                raise OSError('insufficient synthetic staging space')
            record = record.advance(State.STAGING)
            if record.state is not State.STAGING:
                raise ValueError('invalid staging transition')
            os.mkdir(_STAGE, 0o700, dir_fd=self._fd)
            stage_fd = os.open(_STAGE, _DIRECTORY, dir_fd=self._fd)
            try:
                _assert_named_directory(self._fd, _STAGE, stage_fd)
                if os.fstat(stage_fd).st_dev != os.fstat(self._fd).st_dev:
                    raise ValueError('staging crossed a filesystem boundary')
                _write_new(stage_fd, _PLAN, plan_bytes)
                for entry, payload in payloads:
                    _write_new(stage_fd, entry.month + '.fixture', payload)
                os.fsync(stage_fd)
                os.fsync(self._fd)
                record = record.advance(State.VERIFYING)
                if record.state is not State.VERIFYING:
                    raise ValueError('invalid verification transition')
                names = {_PLAN, *(entry.month + '.fixture' for entry, _ in payloads)}
                if set(os.listdir(stage_fd)) != names:
                    raise ValueError('staged inventory differs from plan')
                _, _, plan_signature = _read_verified(stage_fd, _PLAN, plan_bytes)
                signatures = {_PLAN: plan_signature}
                rows = []
                for entry, payload in payloads:
                    name = entry.month + '.fixture'
                    digest, size, signatures[name] = _read_verified(stage_fd, name, payload)
                    source_after = fixture_bytes(entry.month)
                    if source_after != payload:
                        raise ValueError('synthetic source changed')
                    rows.append(dict(
                        month=entry.month, expected_sha256=entry.expected_sha256,
                        staged_sha256=digest, source_before_sha256=_sha(payload),
                        source_after_sha256=_sha(source_after),
                        source_bytes=len(payload), staged_bytes=size))
                _assert_named_directory(self._fd, _STAGE, stage_fd)
                self._assert_root()
                self._assert_lock(lock_fd)
                if set(os.listdir(stage_fd)) != names or set(os.listdir(self._fd)) != {_LOCK, _STAGE}:
                    raise ValueError('staging inventory changed')
                for name, signature in signatures.items():
                    if _signature(_named_stat(stage_fd, name)) != signature:
                        raise ValueError('staged file changed after readback')
                if _available(stage_fd) < _RESERVE_BYTES:
                    raise OSError('synthetic staging reserve exhausted')
                evidence = dict(plan_sha256=plan.fingerprint, inventory=rows,
                                inventory_complete=True, permissions_checked=True,
                                storage_checked=True, development_only=True,
                                synthetic_only=True)
                verified = record.advance(State.VERIFIED, evidence)
                if verified.state is not State.VERIFIED:
                    raise ValueError('synthetic staging verification blocked')
                self._staged = (_identity(os.fstat(stage_fd)), verified)
                return verified
            finally:
                os.close(stage_fd)
