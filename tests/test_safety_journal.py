import tempfile
import unittest
from pathlib import Path
from autotrader.safety_journal import append,recover
from autotrader.integrated_safety import SafetyAssessment
from autotrader.supervisor_health import Clock

class SafetyJournalTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.journal=self.root/"safety-journal"
        self.assessment=SafetyAssessment("persistent_halt","exposure_unresolved",True,False)
    def add(self,stamp):
        return append(self.root,Clock("12345678-1234-1234-1234-123456789abc",stamp,stamp),self.assessment)
    def test_replay_checkpoint(self):
        first=self.add(1000)
        second=self.add(1001)
        self.assertEqual(first[0],1)
        self.assertEqual(second[0],2)
        self.assertNotEqual(first[1],second[1])
        self.assertEqual(recover(self.root,expected_checkpoint=second),second)
    def test_mutation(self):
        self.add(1000)
        p=self.journal/"00000001.json"
        p.write_text(p.read_text().replace("exposure_unresolved","forged"))
        with self.assertRaises(ValueError):
            recover(self.root)
    def test_gap(self):
        self.add(1000)
        self.add(1001)
        (self.journal/"00000001.json").unlink()
        with self.assertRaises(ValueError):
            recover(self.root)
    def test_suffix_truncation(self):
        first=self.add(1000)
        second=self.add(1001)
        (self.journal/"00000002.json").unlink()
        self.assertEqual(recover(self.root),first)
        with self.assertRaises(ValueError):
            recover(self.root,expected_checkpoint=second)
    def test_clock_regression(self):
        first=self.add(1000)
        with self.assertRaises(ValueError):
            self.add(999)
        self.assertEqual(recover(self.root),first)
    def test_duplicate_sequence(self):
        self.add(1000)
        p=self.journal/"00000001.json"
        (self.journal/"00000002.json").write_bytes(p.read_bytes())
        with self.assertRaises(ValueError):
            recover(self.root)

    def test_snapshot_consistency(self):
        from autotrader.integrated_safety import record_safety
        from autotrader.safety_journal import validate_snapshot
        clock=Clock("12345678-1234-1234-1234-123456789abc",1000,1000)
        record_safety(self.root,None,clock,None,None)
        self.assertEqual(validate_snapshot(self.root),recover(self.root))
    def test_snapshot_mutation(self):
        from autotrader.integrated_safety import record_safety
        from autotrader.safety_journal import validate_snapshot
        clock=Clock("12345678-1234-1234-1234-123456789abc",1000,1000)
        record_safety(self.root,None,clock,None,None)
        path=self.root/"integrated-safety.json"
        path.write_text(path.read_text().replace('"trading_authorized":false','"trading_authorized":true'))
        with self.assertRaises(ValueError):
            validate_snapshot(self.root)
    def test_interrupted_publication(self):
        from unittest.mock import patch
        from autotrader.integrated_safety import record_safety
        from autotrader.safety_journal import validate_snapshot
        from autotrader.supervisor_interlock import halt_status
        clock=Clock("12345678-1234-1234-1234-123456789abc",1000,1000)
        record_safety(self.root,None,clock,None,None)
        first=validate_snapshot(self.root)
        with patch("autotrader.integrated_safety.publish",side_effect=OSError("interrupted")):
            result=record_safety(self.root,None,clock,None,None)
        self.assertEqual(result.failed_component,"persistence")
        self.assertEqual(recover(self.root)[0],first[0]+1)
        with self.assertRaises(ValueError):
            validate_snapshot(self.root)
        self.assertEqual(halt_status(self.root),"persistent_halt")

    def test_reconstruct_missing_and_idempotent(self):
        from autotrader.safety_journal import reconstruct_snapshot,validate_snapshot
        checkpoint=self.add(1000)
        self.assertEqual(reconstruct_snapshot(self.root,expected_checkpoint=checkpoint),checkpoint)
        self.assertEqual(validate_snapshot(self.root),checkpoint)
        path=self.root/"integrated-safety.json"
        before=path.stat().st_ino
        self.assertEqual(reconstruct_snapshot(self.root,expected_checkpoint=checkpoint),checkpoint)
        self.assertEqual(path.stat().st_ino,before)
    def test_reconstruct_older(self):
        from autotrader.safety_journal import reconstruct_snapshot,validate_snapshot
        first=self.add(1000)
        reconstruct_snapshot(self.root,expected_checkpoint=first)
        second=self.add(1001)
        self.assertEqual(reconstruct_snapshot(self.root,expected_checkpoint=second),second)
        self.assertEqual(validate_snapshot(self.root),second)
    def test_reconstruct_preserves_corruption(self):
        from autotrader.safety_journal import reconstruct_snapshot
        checkpoint=self.add(1000)
        reconstruct_snapshot(self.root,expected_checkpoint=checkpoint)
        path=self.root/"integrated-safety.json"
        path.write_text('{"journal_sequence":1}')
        before=path.read_bytes()
        with self.assertRaises(ValueError):
            reconstruct_snapshot(self.root,expected_checkpoint=checkpoint)
        self.assertEqual(path.read_bytes(),before)
    def test_reconstruct_checkpoint_mismatch(self):
        from autotrader.safety_journal import reconstruct_snapshot
        first=self.add(1000)
        self.add(1001)
        with self.assertRaises(ValueError):
            reconstruct_snapshot(self.root,expected_checkpoint=first)
        self.assertFalse((self.root/"integrated-safety.json").exists())
    def test_reconstruct_missing_halt(self):
        from autotrader.safety_journal import reconstruct_snapshot
        checkpoint=self.add(1000)
        (self.root/"halt.json").unlink()
        with self.assertRaises(ValueError):
            reconstruct_snapshot(self.root,expected_checkpoint=checkpoint)
