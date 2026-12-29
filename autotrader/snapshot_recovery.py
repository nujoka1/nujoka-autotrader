"""Read-only namespace inspection for interrupted Linux synthetic fixtures.

This is conservative classification, not adoption, resume, or content proof.
"""
import fcntl
import os
from pathlib import Path
import re

from .snapshot_plan import SnapshotPlan
from .snapshot_staging import (
    _DIRECTORY, _READ_FILE, _LOCK, _STAGE, _PLAN, _identity,
    _named_stat, _private_directory, _private_file, _signature, fixture_bytes, _sha,
)
from .snapshot_publication import _PUBLISHED, _RECEIPT

_NAME = re.compile(r'autotrader-snapshot-fixture-[a-z0-9_]{8}')


def _report(classification, reason):
    return dict(classification=classification, reason=reason, synthetic_only=True,
                payload_read=False, recovery_authorized=False,
                filesystem_publication_verified=False, crash_durability_verified=False,
                immutable_custody_verified=False, dataset_provenance_verified=False,
                research_authorized=False, trading_authorized=False)


def _inspect_directory(root, name, plan):
    directory = os.open(name, _DIRECTORY, dir_fd=root)
    try:
        info = os.fstat(directory)
        _private_directory(info)
        if (_identity(info) != _identity(_named_stat(root, name))
                or info.st_dev != os.fstat(root).st_dev):
            raise ValueError('directory identity mismatch')
        expected = {_PLAN: len((plan.canonical() + '\n').encode('utf-8'))}
        expected.update((entry.month + '.fixture', entry.expected_bytes)
                        for entry in plan.inventory)
        names = set(os.listdir(directory))
        if names not in (set(expected), set(expected) | {_RECEIPT}):
            return 'BLOCKED_REVIEW', 'incomplete or unexpected artifact names'
        signatures = {}
        for artifact in names:
            meta = _named_stat(directory, artifact)
            _private_file(meta, 0o400)
            if artifact in expected and meta.st_size != expected[artifact]:
                return 'BLOCKED_REVIEW', 'artifact size differs from expected fixture'
            if artifact == _RECEIPT and not 0 < meta.st_size <= 1024 * 1024:
                return 'BLOCKED_REVIEW', 'prepared receipt size invalid'
            signatures[artifact] = _signature(meta)
        if set(os.listdir(directory)) != names:
            raise ValueError('directory membership changed')
        for artifact, signature in signatures.items():
            if _signature(_named_stat(directory, artifact)) != signature:
                raise ValueError('artifact metadata changed')
        if _identity(_named_stat(root, name)) != _identity(info):
            raise ValueError('directory identity changed')
        if name == _PUBLISHED:
            if _RECEIPT not in names:
                return 'BLOCKED_REVIEW', 'published namespace lacks prepared receipt'
            return 'PUBLISHED_REVIEW', 'visible destination; completion and content unverified'
        if _RECEIPT in names:
            return 'PREPARED_REVIEW', 'prepared stage; completion and content unverified'
        return 'STAGED_REVIEW', 'stage namespace present; content unverified'
    finally:
        os.close(directory)


def inspect_synthetic_workspace(path, plan):
    """Inspect metadata only; all outcomes deny adoption and authorization.

    Only lexical /tmp/<generated fixture name> is accepted. Names and metadata
    do not prove authenticity. A trusted operator must identify the workspace.
    The lock is opened read-only for nonblocking exclusion, never created.
    """
    if (type(path) is not type(Path('/tmp')) or path.parent != Path('/tmp')
            or _NAME.fullmatch(path.name) is None or type(plan) is not SnapshotPlan):
        return _report('BLOCKED_REVIEW', 'invalid synthetic workspace or plan')
    root = None
    guard = None
    try:
        plan.validate()
        for entry in plan.inventory:
            fixture = fixture_bytes(entry.month)
            if (len(fixture), _sha(fixture)) != (entry.expected_bytes, entry.expected_sha256):
                raise ValueError('plan does not describe generated synthetic fixtures')
        before = path.lstat()
        _private_directory(before)
        root = os.open(path, _DIRECTORY)
        root_info = os.fstat(root)
        _private_directory(root_info)
        if _identity(root_info) != _identity(before):
            raise ValueError('root identity mismatch')
        named = _named_stat(root, _LOCK)
        _private_file(named, 0o600)
        guard = os.open(_LOCK, _READ_FILE, dir_fd=root)
        lock_info = os.fstat(guard)
        _private_file(lock_info, 0o600)
        if _identity(lock_info) != _identity(named):
            raise ValueError('lock identity mismatch')
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return _report('BUSY_REVIEW', 'cooperating writer holds lock')
        if (_identity(path.lstat()) != _identity(root_info)
                or _signature(_named_stat(root, _LOCK)) != _signature(lock_info)):
            raise ValueError('workspace changed before inspection')
        names = set(os.listdir(root))
        if names == {_LOCK}:
            outcome = ('UNSTARTED_REVIEW', 'no stage or destination observed')
        elif names == {_LOCK, _STAGE}:
            outcome = _inspect_directory(root, _STAGE, plan)
        elif names == {_LOCK, _PUBLISHED}:
            outcome = _inspect_directory(root, _PUBLISHED, plan)
        else:
            outcome = ('BLOCKED_REVIEW', 'ambiguous workspace namespace')
        if (_identity(path.lstat()) != _identity(root_info)
                or _signature(_named_stat(root, _LOCK)) != _signature(lock_info)
                or set(os.listdir(root)) != names):
            raise ValueError('workspace changed during inspection')
        _private_directory(path.lstat())
        return _report(*outcome)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        return _report('BLOCKED_REVIEW', 'invalid, incomplete or inaccessible workspace metadata')
    finally:
        if guard is not None:
            os.close(guard)
        if root is not None:
            os.close(root)
