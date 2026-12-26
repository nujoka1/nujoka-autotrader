"""Synthetic Linux filesystem tests; no user data paths or market payloads."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import unittest
from unittest.mock import patch

from autotrader.snapshot_lifecycle import State
from autotrader.snapshot_plan import SnapshotPlan
from autotrader import snapshot_staging as staging


def plan():
    # Independently spell the expected fixture format, rather than generating
    # the expected digest by calling the implementation under test.
    rows = []
    for month in ('2016-12', '2024-12'):
        data = ('AUTOTRADER SYNTHETIC SNAPSHOT FIXTURE v1:' + month + '\n').encode('ascii')
        rows.append(dict(month=month, expected_sha256=hashlib.sha256(data).hexdigest(),
                         expected_bytes=len(data)))
    return SnapshotPlan.from_inventory(rows)


class SnapshotStagingTests(unittest.TestCase):
    def setUp(self):
        self.workspace = staging.SyntheticWorkspace()
        self.root = self.workspace.path
        self.stage = self.root / 'stage'
        self.addCleanup(shutil.rmtree, self.root)
        self.addCleanup(self.workspace.close)

    def test_verified_stage_contains_only_expected_private_artifacts(self):
        expected = plan()
        result = self.workspace.stage(expected)
        self.assertIs(result.state, State.VERIFIED)
        self.assertEqual(result.plan_sha256, expected.fingerprint)
        self.assertEqual(set(p.name for p in self.root.iterdir()), {'writer.lock', 'stage'})
        self.assertEqual(set(p.name for p in self.stage.iterdir()),
                         {'plan.json', '2016-12.fixture', '2024-12.fixture'})
        for directory in (self.root, self.stage):
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.root / 'writer.lock').stat().st_mode), 0o600)
        self.assertEqual((self.stage / 'plan.json').read_text(), expected.canonical() + '\n')
        self.assertEqual(stat.S_IMODE((self.stage / 'plan.json').stat().st_mode), 0o400)
        receipt = json.loads(result.evidence)
        for row, entry in zip(receipt['inventory'], expected.inventory):
            path = self.stage / (entry.month + '.fixture')
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o400)
            self.assertEqual(path.stat().st_nlink, 1)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), entry.expected_sha256)
            self.assertEqual(row['staged_sha256'], entry.expected_sha256)
            self.assertEqual(row['staged_bytes'], entry.expected_bytes)
        for key, value in result.report().items():
            if key.endswith(('_authorized', '_verified')):
                self.assertIs(value, False)

    def test_nonfixture_plan_rejected_before_stage_creation(self):
        for altered in (
            SnapshotPlan.from_inventory([dict(month='2024-12', expected_sha256='a'*64,
                                             expected_bytes=10)]),
            None, self.root,
        ):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                self.workspace.stage(altered)
            self.assertFalse(self.stage.exists())

    def test_storage_reserve_rejection_before_stage_creation(self):
        with patch.object(staging, '_available', return_value=0):
            with self.assertRaisesRegex(OSError, 'insufficient'):
                self.workspace.stage(plan())
        self.assertFalse(self.stage.exists())

    def test_owner_only_root_required(self):
        self.root.chmod(0o755)
        try:
            with self.assertRaises(ValueError):
                self.workspace.stage(plan())
            self.assertFalse(self.stage.exists())
        finally:
            self.root.chmod(0o700)

    def test_repeat_stage_cannot_overwrite_existing_artifacts(self):
        self.workspace.stage(plan())
        old = {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.stage.iterdir()}
        with self.assertRaises(FileExistsError):
            self.workspace.stage(plan())
        self.assertEqual(old, {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.stage.iterdir()})

    def test_existing_symlink_stage_rejected_without_following(self):
        target = self.root / 'other'
        target.mkdir()
        marker = target / 'marker'
        marker.write_bytes(b'synthetic sentinel')
        self.stage.symlink_to(target, target_is_directory=True)
        with self.assertRaises(FileExistsError):
            self.workspace.stage(plan())
        self.assertEqual(marker.read_bytes(), b'synthetic sentinel')
        self.assertEqual(list(target.iterdir()), [marker])

    def test_missing_or_replaced_persistent_lock_rejected(self):
        guard = self.root / 'writer.lock'
        moved = self.root / 'original.lock'
        guard.rename(moved)
        with self.assertRaises(FileNotFoundError):
            self.workspace.stage(plan())
        guard.write_bytes(b'')
        guard.chmod(0o600)
        with self.assertRaises(ValueError):
            self.workspace.stage(plan())
        self.assertFalse(self.stage.exists())

    def test_linked_lock_rejected(self):
        guard = self.root / 'writer.lock'
        os.link(guard, self.root / 'alias.lock')
        with self.assertRaises(ValueError):
            self.workspace.stage(plan())
        self.assertFalse(self.stage.exists())

    def test_symlink_lock_rejected(self):
        guard = self.root / 'writer.lock'
        guard.rename(self.root / 'original.lock')
        guard.symlink_to(self.root / 'original.lock')
        with self.assertRaises((ValueError, OSError)):
            self.workspace.stage(plan())
        self.assertFalse(self.stage.exists())

    def test_cross_process_lock_exclusion_and_release(self):
        command = (
            'import fcntl, sys\n'
            'with open(sys.argv[1], "rb") as guard:\n'
            ' fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)\n'
        )
        with self.workspace._writer():
            completed = subprocess.run([sys.executable, '-c', command, str(self.root / 'writer.lock')],
                                       capture_output=True, text=True, timeout=5, check=False)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn('BlockingIOError', completed.stderr)
            with self.assertRaises(BlockingIOError):
                self.workspace.stage(plan())
            self.assertFalse(self.stage.exists())
        completed = subprocess.run([sys.executable, '-c', command, str(self.root / 'writer.lock')],
                                   capture_output=True, text=True, timeout=5, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIs(self.workspace.stage(plan()).state, State.VERIFIED)

    def test_partial_writes_are_completed_and_verified(self):
        original = os.write

        def short_write(fd, payload):
            return original(fd, payload[:max(1, len(payload) // 2)])

        with patch.object(staging.os, 'write', side_effect=short_write):
            self.assertIs(self.workspace.stage(plan()).state, State.VERIFIED)

    def test_reserve_exhausted_after_staging_blocks_success(self):
        with patch.object(staging, '_available', side_effect=[10 * 1024 * 1024, 0]):
            with self.assertRaisesRegex(OSError, 'reserve exhausted'):
                self.workspace.stage(plan())
        self.assertTrue(self.stage.is_dir())
        with self.assertRaises(FileExistsError):
            self.workspace.stage(plan())

    def test_failed_write_retains_stage_and_blocks_retry(self):
        with patch.object(staging.os, 'write', return_value=0):
            with self.assertRaisesRegex(OSError, 'zero-progress'):
                self.workspace.stage(plan())
        self.assertTrue(self.stage.is_dir())
        self.assertTrue((self.stage / 'plan.json').exists())
        with self.assertRaises(FileExistsError):
            self.workspace.stage(plan())

    def test_fsync_failure_retains_stage_and_blocks_retry(self):
        with patch.object(staging.os, 'fsync', side_effect=OSError('synthetic sync failure')):
            with self.assertRaisesRegex(OSError, 'synthetic sync failure'):
                self.workspace.stage(plan())
        self.assertTrue(self.stage.is_dir())
        with self.assertRaises(FileExistsError):
            self.workspace.stage(plan())

    def test_same_size_content_tamper_is_rejected(self):
        original = staging._write_new

        def tamper(fd, name, payload):
            original(fd, name, payload)
            if name == '2024-12.fixture':
                path = self.stage / name
                path.chmod(0o600)
                path.write_bytes(b'X' * len(payload))
                path.chmod(0o400)

        with patch.object(staging, '_write_new', side_effect=tamper):
            with self.assertRaisesRegex(ValueError, 'content differs'):
                self.workspace.stage(plan())
        with self.assertRaises(FileExistsError):
            self.workspace.stage(plan())

    def test_tampered_plan_rejected(self):
        original = staging._write_new

        def tamper(fd, name, payload):
            original(fd, name, payload)
            if name == 'plan.json':
                path = self.stage / name
                path.chmod(0o600)
                path.write_bytes(b'X' * len(payload))
                path.chmod(0o400)

        with patch.object(staging, '_write_new', side_effect=tamper):
            with self.assertRaisesRegex(ValueError, 'content differs'):
                self.workspace.stage(plan())

    def test_unexpected_artifact_and_writable_artifact_rejected(self):
        original = staging._write_new

        def extra(fd, name, payload):
            original(fd, name, payload)
            if name == '2024-12.fixture':
                (self.stage / 'unexpected').write_bytes(b'synthetic extra')

        with patch.object(staging, '_write_new', side_effect=extra):
            with self.assertRaisesRegex(ValueError, 'inventory differs'):
                self.workspace.stage(plan())
        (self.stage / 'unexpected').unlink()
        artifact = self.stage / '2024-12.fixture'
        artifact.chmod(0o600)
        with self.assertRaises(ValueError):
            staging._read_verified(self._open_stage(), artifact.name,
                                   staging.fixture_bytes('2024-12'))

    def _open_stage(self):
        fd = os.open(self.stage, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        return fd

    def test_symlink_hardlink_fifo_and_directory_rejected_before_read_open(self):
        self.workspace.stage(plan())
        fd = self._open_stage()
        source = self.stage / '2016-12.fixture'
        (self.stage / 'symlink').symlink_to(source)
        os.link(source, self.stage / 'hardlink')
        os.mkfifo(self.stage / 'fifo', 0o400)
        (self.stage / 'directory').mkdir(mode=0o400)
        for name in ('symlink', 'hardlink', 'fifo', 'directory'):
            with self.subTest(name=name), patch.object(staging.os, 'open') as opened:
                with self.assertRaises(ValueError):
                    staging._read_verified(fd, name, staging.fixture_bytes('2016-12'))
                opened.assert_not_called()
        (self.stage / 'directory').chmod(0o700)

    def test_post_readback_metadata_change_rejected(self):
        original = staging._read_verified

        def tamper(fd, name, payload):
            result = original(fd, name, payload)
            if name == '2024-12.fixture':
                (self.stage / '2016-12.fixture').chmod(0o600)
            return result

        with patch.object(staging, '_read_verified', side_effect=tamper):
            with self.assertRaisesRegex(ValueError, 'changed after readback'):
                self.workspace.stage(plan())

    def test_root_path_replacement_and_closed_handle_rejected(self):
        moved = Path(str(self.root) + '-moved')
        self.root.rename(moved)
        self.root.mkdir(mode=0o700)
        try:
            with self.assertRaisesRegex(ValueError, 'path identity changed'):
                self.workspace.stage(plan())
            self.assertFalse(self.stage.exists())
        finally:
            self.root.rmdir()
            moved.rename(self.root)
        self.workspace.close()
        with self.assertRaisesRegex(ValueError, 'closed'):
            self.workspace.stage(plan())
        self.assertFalse(self.stage.exists())
