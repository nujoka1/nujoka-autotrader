"""Atomic no-overwrite publication for live synthetic workspaces on Linux.

A prepared receipt does not establish durable completion or authorize research.
"""
import ctypes
import errno
import json
import os

from .snapshot_lifecycle import Lifecycle, State
from .snapshot_plan import canonical_json
from .snapshot_staging import (
    SyntheticWorkspace, fixture_bytes, _LOCK, _STAGE, _PLAN, _DIRECTORY,
    _RESERVE_BYTES, _assert_named_directory, _available, _identity, _named_stat,
    _read_verified, _sha, _signature, _write_new,
)

_PUBLISHED = 'published'
_RECEIPT = 'publication-prepared.json'
_RENAME_NOREPLACE = 1


def _rename_noreplace(directory):
    """Linux renameat2: no fallback to a check-then-rename operation."""
    library = ctypes.CDLL(None, use_errno=True)
    try:
        rename = library.renameat2
    except AttributeError as exc:
        raise OSError(errno.ENOSYS, 'renameat2 unavailable') from exc
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                       ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    ctypes.set_errno(0)
    if rename(directory, os.fsencode(_STAGE), directory, os.fsencode(_PUBLISHED),
              _RENAME_NOREPLACE) != 0:
        code = ctypes.get_errno() or errno.EIO
        raise OSError(code, os.strerror(code))


def _recheck_inventory(workspace, directory, record, lock_fd, signatures):
    workspace._assert_root()
    workspace._assert_lock(lock_fd)
    _assert_named_directory(workspace._fd, _STAGE, directory)
    if set(os.listdir(workspace._fd)) != {_LOCK, _STAGE}:
        raise FileExistsError('unexpected workspace entries before publication')
    if set(os.listdir(directory)) != set(signatures):
        raise ValueError('unexpected stage entries before publication')
    if _identity(os.fstat(directory)) != workspace._staged[0]:
        raise ValueError('stage identity differs from verified stage')
    for name, signature in signatures.items():
        if _signature(_named_stat(directory, name)) != signature:
            raise ValueError('stage artifact changed since readback')
    if record.report()['state'] != State.VERIFIED.value:
        raise ValueError('invalid verified lifecycle')


def publish_synthetic(workspace, record):
    """Publish exactly one verified fixture in its original live workspace.

    Returns logical PUBLISHED only after no-replace rename, parent fsync, and
    final identity checks. Any failure raises; a prepared receipt or visible
    destination on disk is not by itself a successful result. No retry or
    cleanup is attempted, even when the failure happened after rename.
    """
    if type(workspace) is not SyntheticWorkspace or type(record) is not Lifecycle:
        raise ValueError('expected live synthetic workspace and record')
    with workspace._writer() as lock_fd:
        if (workspace._staged is None or record is not workspace._staged[1]
                or record.report()['state'] != State.VERIFIED.value):
            raise ValueError('record is not the live verified staging result')
        if workspace._publication_attempted:
            raise FileExistsError('publication already attempted; review required')
        workspace._publication_attempted = True
        if set(os.listdir(workspace._fd)) != {_LOCK, _STAGE}:
            raise FileExistsError('unexpected workspace entries before publication')
        directory = os.open(_STAGE, _DIRECTORY, dir_fd=workspace._fd)
        try:
            _assert_named_directory(workspace._fd, _STAGE, directory)
            if _identity(os.fstat(directory)) != workspace._staged[0]:
                raise ValueError('stage identity differs from verified stage')
            plan = record.plan
            expected = {_PLAN: (plan.canonical() + '\n').encode('utf-8')}
            expected.update((entry.month + '.fixture', fixture_bytes(entry.month))
                            for entry in plan.inventory)
            if set(os.listdir(directory)) != set(expected):
                raise ValueError('staged inventory differs from plan')
            signatures = {}
            for name, payload in expected.items():
                digest, size, signatures[name] = _read_verified(directory, name, payload)
                if name != _PLAN:
                    entry = next(e for e in plan.inventory if name == e.month + '.fixture')
                    if (digest, size) != (entry.expected_sha256, entry.expected_bytes):
                        raise ValueError('staged artifact differs from frozen plan')
            # The verified record binds these exact expected hashes and sizes.
            candidate = record.advance(State.PUBLISHED, json.loads(record.evidence))
            if candidate.state is not State.PUBLISHED:
                raise ValueError('publication evidence rejected')
            receipt = (canonical_json({
                'schema': 'autotrader.synthetic_snapshot_publication',
                'version': 1,
                'status': 'PREPARED',
                'plan_sha256': record.plan_sha256,
                'evidence': json.loads(record.evidence),
                'synthetic_only': True,
                'research_authorized': False,
                'trading_authorized': False,
            }) + '\n').encode('utf-8')
            if _available(directory) < len(receipt) + _RESERVE_BYTES:
                raise OSError('insufficient publication reserve')
            _recheck_inventory(workspace, directory, record, lock_fd, signatures)
            _write_new(directory, _RECEIPT, receipt)
            digest, size, signatures[_RECEIPT] = _read_verified(directory, _RECEIPT, receipt)
            if (digest, size) != (_sha(receipt), len(receipt)):
                raise ValueError('prepared receipt readback mismatch')
            os.fsync(directory)
            _recheck_inventory(workspace, directory, record, lock_fd, signatures)
            _rename_noreplace(workspace._fd)
            # No return if durability barrier fails, even if rename succeeded.
            os.fsync(workspace._fd)
            workspace._assert_root()
            workspace._assert_lock(lock_fd)
            _assert_named_directory(workspace._fd, _PUBLISHED, directory)
            if set(os.listdir(workspace._fd)) != {_LOCK, _PUBLISHED}:
                raise ValueError('ambiguous publication namespace')
            if set(os.listdir(directory)) != set(signatures):
                raise ValueError('published inventory changed')
            for name, signature in signatures.items():
                if _signature(_named_stat(directory, name)) != signature:
                    raise ValueError('published artifact changed')
            return candidate
        finally:
            os.close(directory)
