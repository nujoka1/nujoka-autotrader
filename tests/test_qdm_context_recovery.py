import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from autotrader import qdm_bulk, qdm_context_recovery as recovery
from autotrader.processing_lock import lock


class ContextRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.guard = self.base / "data/raw/dukascopy/EURUSD/.qdm-bulk.lock"
        with lock(self.guard):
            pass
        self.folder = self.base / "data/context/raw/dukascopy/USDJPY/2021/10"
        self.stage = self.folder / "staging"
        self.stage.mkdir(parents=True)
        self.month = date(2021, 10, 1)
        self.stop = date(2021, 10, 31)
        self.part = self.folder / "manifest.json.part"
        self.final = self.folder / "ticks.csv"
        self.manifest = self.folder / "manifest.json"

    def prepare(self, *, final=False):
        p = self.final if final else self.stage / "USDJPY-TICK-No Session.csv"
        p.write_text("DateTime,Bid,Ask,Volume\n20211001 00:00:00.000,110,111,1\n")
        self.part.write_text(json.dumps(dict(start=str(self.month), end_inclusive=str(self.stop),
             validation=qdm_bulk.validate(p, self.month, self.stop), **qdm_bulk._identity("USDJPY"))))
        return p

    def run_recovery(self, apply=False):
        return recovery.recover(self.base, "USDJPY", self.month, apply=apply)

    def test_dry_run_and_staged_recovery(self):
        p = self.prepare()
        original = p.read_bytes()
        manifest = self.part.read_bytes()
        self.assertEqual(self.run_recovery()["status"], "recoverable_structural_only")
        self.assertTrue(p.exists())
        self.assertFalse(self.final.exists())
        self.assertEqual(self.run_recovery(True)["status"], "recovered_structural_only")
        self.assertEqual(self.final.read_bytes(), original)
        self.assertEqual(self.manifest.read_bytes(), manifest)
        self.assertFalse(p.exists())
        self.assertEqual(self.run_recovery(True)["status"], "already_structural_only")

    def test_final_csv_with_part(self):
        self.prepare(final=True)
        self.assertEqual(self.run_recovery(True)["source"], "final_csv")
        self.assertTrue(self.manifest.exists())

    def test_corrupted_same_size_data_rejected(self):
        p = self.prepare()
        p.write_text(p.read_text().replace(",110,111,", ",109,111,"))
        with self.assertRaises(ValueError):
            self.run_recovery(True)
        self.assertTrue(p.exists())
        self.assertFalse(self.final.exists())

    def test_no_manifest_no_promotion(self):
        p = self.prepare()
        self.part.unlink()
        self.assertEqual(self.run_recovery(True)["status"], "no_recoverable_publication")
        self.assertTrue(p.exists())

    def test_wrong_symbol_and_symlink_rejected(self):
        p = self.prepare()
        wrong = p.rename(self.stage / "GBPUSD-TICK.csv")
        with self.assertRaises(ValueError):
            self.run_recovery(True)
        wrong.rename(p)
        outside = self.base / "elsewhere.csv"
        p.rename(outside)
        p.symlink_to(outside)
        with self.assertRaises(ValueError):
            self.run_recovery(True)
        self.assertFalse(self.final.exists())

    def test_interrupted_between_renames_resumes(self):
        self.prepare()
        original = Path.rename
        def injected(path, target):
            if path == self.part:
                raise OSError("injected publication interruption")
            return original(path, target)
        with patch.object(Path, "rename", injected):
            with self.assertRaises(OSError):
                self.run_recovery(True)
        self.assertTrue(self.final.exists())
        self.assertTrue(self.part.exists())
        self.assertFalse(self.manifest.exists())
        self.assertEqual(self.run_recovery(True)["status"], "recovered_structural_only")

    def test_writer_lock_blocks_recovery(self):
        self.prepare()
        with lock(self.guard):
            with self.assertRaises(BlockingIOError):
                self.run_recovery(True)

    def test_outside_development_rejected(self):
        with self.assertRaises(ValueError):
            recovery.recover(self.base, "USDJPY", date(2025, 1, 1), apply=True)
