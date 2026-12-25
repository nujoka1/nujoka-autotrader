"""Synthetic publication tests: no real datasets and no restart authorization."""
from dataclasses import replace
import errno
import hashlib
import json
import os
import shutil
import unittest
from unittest.mock import patch

from autotrader.snapshot_lifecycle import State
from autotrader.snapshot_staging import SyntheticWorkspace
from autotrader import snapshot_publication as publication
from autotrader.snapshot_plan import SnapshotPlan


def plan():
    rows = []
    for month in ("2016-12", "2024-12"):
        payload = ("AUTOTRADER SYNTHETIC SNAPSHOT FIXTURE v1:" + month + "\n").encode("ascii")
        rows.append(dict(month=month, expected_sha256=hashlib.sha256(payload).hexdigest(),
                         expected_bytes=len(payload)))
    return SnapshotPlan.from_inventory(rows)


class SnapshotPublicationTests(unittest.TestCase):
    def setUp(self):
        self.workspace = SyntheticWorkspace()
        self.root = self.workspace.path
        self.stage = self.root / 'stage'
        self.published = self.root / 'published'
        self.addCleanup(shutil.rmtree, self.root)
        self.addCleanup(self.workspace.close)

    def test_atomic_directory_publication_and_prepared_receipt(self):
        verified = self.workspace.stage(plan())
        identity = self.stage.stat().st_ino
        result = publication.publish_synthetic(self.workspace, verified)
        self.assertIs(result.state, State.PUBLISHED)
        self.assertFalse(self.stage.exists())
        self.assertEqual(self.published.stat().st_ino, identity)
        self.assertEqual(set(p.name for p in self.published.iterdir()),
                         {'plan.json', '2016-12.fixture', '2024-12.fixture',
                          'publication-prepared.json'})
        receipt = json.loads((self.published / 'publication-prepared.json').read_bytes())
        self.assertEqual(receipt['status'], 'PREPARED')
        self.assertEqual(receipt['plan_sha256'], verified.plan_sha256)
        self.assertEqual(receipt['evidence'], json.loads(verified.evidence))
        self.assertIs(receipt['research_authorized'], False)
        self.assertIs(receipt['trading_authorized'], False)
        for key, value in result.report().items():
            if key.endswith(('_verified', '_authorized')):
                self.assertIs(value, False)

    def test_receipt_and_stage_sync_precede_rename_and_parent_sync_follows(self):
        record = self.workspace.stage(plan())
        events = []
        original_sync = os.fsync
        original_rename = publication._rename_noreplace
        root_id = self.root.stat().st_ino
        stage_id = self.stage.stat().st_ino

        def sync(fd):
            inode = os.fstat(fd).st_ino
            events.append('parent-sync' if inode == root_id else
                          'stage-sync' if inode == stage_id else 'receipt-sync')
            return original_sync(fd)

        def rename(fd):
            events.append('rename')
            original_rename(fd)

        with patch.object(publication.os, 'fsync', side_effect=sync):
            with patch.object(publication, '_rename_noreplace', side_effect=rename):
                self.assertIs(publication.publish_synthetic(self.workspace, record).state,
                              State.PUBLISHED)
        self.assertEqual(events, ['receipt-sync', 'stage-sync', 'rename', 'parent-sync'])

    def test_existing_destination_preserved(self):
        record = self.workspace.stage(plan())
        self.published.mkdir()
        marker = self.published / 'marker'
        marker.write_bytes(b'untouched synthetic marker')
        with self.assertRaises(FileExistsError):
            publication.publish_synthetic(self.workspace, record)
        self.assertTrue(self.stage.is_dir())
        self.assertEqual(marker.read_bytes(), b'untouched synthetic marker')
        with self.assertRaises(FileExistsError):
            publication.publish_synthetic(self.workspace, record)

    def test_racing_empty_destination_is_not_replaced(self):
        record = self.workspace.stage(plan())
        original = publication._rename_noreplace

        def race(fd):
            self.published.mkdir()
            identity.append(self.published.stat().st_ino)
            original(fd)

        identity = []
        with patch.object(publication, '_rename_noreplace', side_effect=race):
            with self.assertRaises(FileExistsError):
                publication.publish_synthetic(self.workspace, record)
        self.assertTrue(self.stage.is_dir())
        self.assertEqual(self.published.stat().st_ino, identity[0])
        self.assertEqual(list(self.published.iterdir()), [])

    def test_record_cannot_be_replaced_or_replayed(self):
        record = self.workspace.stage(plan())
        with self.assertRaises(ValueError):
            publication.publish_synthetic(self.workspace, replace(record))
        publication.publish_synthetic(self.workspace, record)
        with self.assertRaises(FileExistsError):
            publication.publish_synthetic(self.workspace, record)

    def test_tampered_staged_artifact_rejected(self):
        record = self.workspace.stage(plan())
        target = self.stage / '2024-12.fixture'
        size = target.stat().st_size
        target.chmod(0o600)
        target.write_bytes(b'X' * size)
        target.chmod(0o400)
        with self.assertRaisesRegex(ValueError, 'content differs'):
            publication.publish_synthetic(self.workspace, record)
        self.assertFalse(self.published.exists())

    def test_stage_replacement_rejected(self):
        record = self.workspace.stage(plan())
        self.stage.rename(self.root / 'original')
        self.stage.mkdir(mode=0o700)
        with self.assertRaises((ValueError, FileExistsError)):
            publication.publish_synthetic(self.workspace, record)
        self.assertFalse(self.published.exists())

    def test_rename_failure_retains_prepared_stage_and_disallows_retry(self):
        record = self.workspace.stage(plan())
        with patch.object(publication, '_rename_noreplace',
                          side_effect=OSError(errno.ENOSYS, 'unsupported')):
            with self.assertRaises(OSError):
                publication.publish_synthetic(self.workspace, record)
        self.assertTrue((self.stage / 'publication-prepared.json').is_file())
        self.assertFalse(self.published.exists())
        with self.assertRaises(FileExistsError):
            publication.publish_synthetic(self.workspace, record)

    def test_parent_sync_failure_after_rename_is_ambiguous(self):
        record = self.workspace.stage(plan())
        original = os.fsync

        def sync(fd):
            if self.published.exists():
                raise OSError('synthetic parent fsync failure')
            return original(fd)

        with patch.object(publication.os, 'fsync', side_effect=sync):
            with self.assertRaisesRegex(OSError, 'parent fsync failure'):
                publication.publish_synthetic(self.workspace, record)
        self.assertTrue(self.published.is_dir())
        self.assertFalse(self.stage.exists())
        self.assertEqual(json.loads((self.published / 'publication-prepared.json').read_bytes())['status'],
                         'PREPARED')
        with self.assertRaises(FileExistsError):
            publication.publish_synthetic(self.workspace, record)

    def test_pre_rename_sync_failure_preserves_stage(self):
        record = self.workspace.stage(plan())
        with patch.object(publication.os, 'fsync', side_effect=OSError('synthetic sync failure')):
            with self.assertRaisesRegex(OSError, 'sync failure'):
                publication.publish_synthetic(self.workspace, record)
        self.assertTrue(self.stage.is_dir())
        self.assertFalse(self.published.exists())

    def test_insufficient_receipt_space_rejected(self):
        record = self.workspace.stage(plan())
        with patch.object(publication, '_available', return_value=0):
            with self.assertRaisesRegex(OSError, 'reserve'):
                publication.publish_synthetic(self.workspace, record)
        self.assertFalse((self.stage / 'publication-prepared.json').exists())
        self.assertFalse(self.published.exists())

    def test_writer_contention_blocks_publication(self):
        record = self.workspace.stage(plan())
        with self.workspace._writer():
            with self.assertRaises(BlockingIOError):
                publication.publish_synthetic(self.workspace, record)
        self.assertFalse(self.published.exists())
        self.assertIs(publication.publish_synthetic(self.workspace, record).state, State.PUBLISHED)
