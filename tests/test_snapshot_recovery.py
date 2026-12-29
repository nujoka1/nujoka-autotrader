"""Actual SIGKILL in generated fixture workspaces; no power-loss simulation."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import unittest
from unittest.mock import patch

from autotrader.snapshot_plan import SnapshotPlan
from autotrader.snapshot_staging import SyntheticWorkspace
from autotrader.snapshot_recovery import inspect_synthetic_workspace
from autotrader.snapshot_publication import publish_synthetic


def plan():
    month = '2024-12'
    data = ('AUTOTRADER SYNTHETIC SNAPSHOT FIXTURE v1:' + month + '\n').encode('ascii')
    return SnapshotPlan.from_inventory([dict(month=month, expected_sha256=hashlib.sha256(data).hexdigest(),
                                             expected_bytes=len(data))])


_CHILD = """
import hashlib, os, signal, sys
from unittest.mock import patch
from autotrader.snapshot_plan import SnapshotPlan
from autotrader import snapshot_staging as s, snapshot_publication as p
point = sys.argv[1]
w = s.SyntheticWorkspace()
print(w.path, flush=True)
data = b'AUTOTRADER SYNTHETIC SNAPSHOT FIXTURE v1:2024-12\\n'
plan = SnapshotPlan.from_inventory([dict(month='2024-12',
    expected_sha256=hashlib.sha256(data).hexdigest(), expected_bytes=len(data))])
def stop():
    os.kill(os.getpid(), signal.SIGKILL)
if point == 'unstarted':
    stop()
if point == 'partial-stage':
    original = s._write_new
    def write(fd, name, payload):
        original(fd, name, payload)
        stop()
    with patch.object(s, '_write_new', side_effect=write):
        w.stage(plan)
r = w.stage(plan)
if point == 'verified-stage':
    stop()
if point == 'prepared':
    with patch.object(p, '_rename_noreplace', side_effect=lambda fd: stop()):
        p.publish_synthetic(w, r)
if point == 'renamed':
    original = p._rename_noreplace
    def rename(fd):
        original(fd)
        stop()
    with patch.object(p, '_rename_noreplace', side_effect=rename):
        p.publish_synthetic(w, r)
if point == 'returned':
    p.publish_synthetic(w, r)
    stop()
raise RuntimeError('unexpected interruption point')
"""


class SnapshotRecoveryTests(unittest.TestCase):
    def assert_denials(self, report):
        self.assertIs(report['payload_read'], False)
        for key, value in report.items():
            if key.endswith(('_authorized', '_verified')):
                self.assertIs(value, False)

    def new_workspace(self):
        w = SyntheticWorkspace()
        self.addCleanup(shutil.rmtree, w.path)
        self.addCleanup(w.close)
        return w

    def test_real_process_termination_at_six_points(self):
        cases = {
            'unstarted': 'UNSTARTED_REVIEW',
            'partial-stage': 'BLOCKED_REVIEW',
            'verified-stage': 'STAGED_REVIEW',
            'prepared': 'PREPARED_REVIEW',
            'renamed': 'PUBLISHED_REVIEW',
            'returned': 'PUBLISHED_REVIEW',
        }
        for point, expected in cases.items():
            with self.subTest(point=point):
                child = subprocess.run([sys.executable, '-B', '-c', _CHILD, point],
                                       capture_output=True, text=True, timeout=10, check=False)
                lines = child.stdout.splitlines()
                self.assertEqual(len(lines), 1, child.stderr)
                root = Path(lines[0])
                self.assertEqual(root.parent, Path('/tmp'))
                self.assertRegex(root.name, r'^autotrader-snapshot-fixture-[a-z0-9_]{8}$')
                self.addCleanup(shutil.rmtree, root)
                self.assertEqual(child.returncode, -signal.SIGKILL, child.stderr)
                before = set(str(p.relative_to(root)) for p in root.rglob('*'))
                report = inspect_synthetic_workspace(root, plan())
                self.assertEqual(report['classification'], expected, report)
                self.assert_denials(report)
                self.assertEqual(before, set(str(p.relative_to(root)) for p in root.rglob('*')))
                self.assertEqual(inspect_synthetic_workspace(root, plan()), report)

    def test_held_lock_is_busy_and_inspection_does_not_release_it(self):
        w = self.new_workspace()
        with w._writer():
            report = inspect_synthetic_workspace(w.path, plan())
            self.assertEqual(report['classification'], 'BUSY_REVIEW')
            self.assert_denials(report)
            with self.assertRaises(BlockingIOError):
                with w._writer():
                    pass
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'UNSTARTED_REVIEW')

    def test_no_payload_open_even_when_stage_content_tampered(self):
        w = self.new_workspace()
        w.stage(plan())
        artifact = w.path / 'stage' / '2024-12.fixture'
        size = artifact.stat().st_size
        artifact.chmod(0o600)
        artifact.write_bytes(b'X' * size)
        artifact.chmod(0o400)
        original = os.open
        opened = []

        def spy(path, flags, *args, **kwargs):
            opened.append((str(path), flags))
            return original(path, flags, *args, **kwargs)

        with patch('autotrader.snapshot_recovery.os.open', side_effect=spy):
            report = inspect_synthetic_workspace(w.path, plan())
        self.assertEqual(report['classification'], 'STAGED_REVIEW')
        self.assert_denials(report)
        self.assertEqual([p for p, _ in opened], [str(w.path), 'writer.lock', 'stage'])
        self.assertTrue(all((flags & os.O_ACCMODE) == os.O_RDONLY for _, flags in opened))

    def test_unexpected_or_conflicting_names_block(self):
        w = self.new_workspace()
        w.stage(plan())
        (w.path / 'published').mkdir()
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')

    def test_missing_guard_not_created_and_symlinks_block(self):
        w = self.new_workspace()
        guard = w.path / 'writer.lock'
        guard.rename(w.path / 'other')
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')
        self.assertFalse(guard.exists())
        guard.symlink_to(w.path / 'other')
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')
        self.assertTrue(guard.is_symlink())

    def test_missing_prepared_receipt_blocks_visible_destination(self):
        w = self.new_workspace()
        result = w.stage(plan())
        publish_synthetic(w, result)
        (w.path / 'published' / 'publication-prepared.json').unlink()
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')

    def test_invalid_root_rejected_before_open(self):
        for path in (Path('/tmp'), Path('/srv/nujoka-autotrader-holdout'), '/tmp',
                     Path('autotrader-snapshot-fixture-abcdefgh')):
            with self.subTest(path=path), patch('autotrader.snapshot_recovery.os.open') as opened:
                self.assertEqual(inspect_synthetic_workspace(path, plan())['classification'],
                                 'BLOCKED_REVIEW')
                opened.assert_not_called()

    def test_nonfixture_plan_rejected_before_open(self):
        w = self.new_workspace()
        invalid = SnapshotPlan.from_inventory([
            dict(month='2024-12', expected_sha256='a'*64, expected_bytes=10)])
        with patch('autotrader.snapshot_recovery.os.open') as opened:
            self.assertEqual(inspect_synthetic_workspace(w.path, invalid)['classification'],
                             'BLOCKED_REVIEW')
            opened.assert_not_called()

    def test_stage_alias_and_artifact_hardlink_are_blocked(self):
        w = self.new_workspace()
        w.stage(plan())
        stage = w.path / 'stage'
        artifact = stage / '2024-12.fixture'
        alias = w.path / 'alias'
        os.link(artifact, alias)
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')
        alias.unlink()
        # The only extra link now lives in another private fixture workspace.
        other = self.new_workspace()
        os.link(artifact, other.path / 'alias')
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')
        (other.path / 'alias').unlink()
        stage.rename(other.path / 'moved')
        stage.symlink_to(other.path / 'moved', target_is_directory=True)
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')

    def test_writable_or_wrong_size_artifact_blocks_metadata_inspection(self):
        w = self.new_workspace()
        w.stage(plan())
        artifact = w.path / 'stage' / '2024-12.fixture'
        artifact.chmod(0o600)
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')
        artifact.write_bytes(b'short')
        artifact.chmod(0o400)
        self.assertEqual(inspect_synthetic_workspace(w.path, plan())['classification'],
                         'BLOCKED_REVIEW')
