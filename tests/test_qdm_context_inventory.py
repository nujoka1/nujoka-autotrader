import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from autotrader import qdm_bulk, qdm_context_inventory as audit
from autotrader.processing_lock import lock


class InventoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.primary = self.base / "data/raw/dukascopy/EURUSD"
        self.primary.mkdir(parents=True)
        self.guard = self.primary / ".qdm-bulk.lock"
        with lock(self.guard):
            pass
        self.raw = self.base / "data/context/raw/dukascopy"
        self.folder = self.raw / "USDJPY/2021/10"
        self.start = date(2021, 10, 1)
        self.stop = date(2021, 10, 31)
        self.end = date(2021, 12, 1)

    def scan(self, **kwargs):
        return audit.inventory(self.base, ["USDJPY"], self.start, self.end, **kwargs)

    def publish(self, *, interrupted=False):
        self.folder.mkdir(parents=True)
        csv = self.folder / "ticks.csv"
        csv.write_text("DateTime,Bid,Ask,Volume\n20211001 00:00:00.000,110,111,1\n")
        info = qdm_bulk.validate(csv, self.start, self.stop)
        manifest = dict(start=str(self.start), end_inclusive=str(self.stop),
                        validation=info, **qdm_bulk._identity("USDJPY"))
        target = self.folder / ("manifest.json.part" if interrupted else "manifest.json")
        target.write_text(json.dumps(manifest))
        return csv, target

    def test_missing_no_directory_created(self):
        result = self.scan()
        self.assertEqual(result["symbols"]["USDJPY"]["counts"], {"missing": 2})
        self.assertFalse(self.raw.exists())

    def test_metadata_does_not_read_csv(self):
        self.publish()
        with patch("autotrader.qdm_bulk.validate", side_effect=AssertionError("unexpected scan")):
            result = self.scan()
        self.assertEqual(result["symbols"]["USDJPY"]["counts"],
                         {"missing": 1, "published_metadata_only": 1})
        self.assertEqual(result["symbols"]["USDJPY"]["first_not_published"], "2021-11-01")
        self.assertFalse(result["research_accepted"])

    def test_structural_revalidation_detects_same_size_corruption(self):
        csv, _ = self.publish()
        self.assertEqual(self.scan(verify_content=True)["partitions"][0]["status"],
                         "structural_only")
        csv.write_text(csv.read_text().replace(",110,111,", ",109,111,"))
        self.assertEqual(self.scan()["partitions"][0]["status"], "published_metadata_only")
        self.assertEqual(self.scan(verify_content=True)["partitions"][0]["status"],
                         "invalid_or_unsafe")

    def test_interrupted_publication_not_promoted(self):
        csv, part = self.publish(interrupted=True)
        before = part.read_bytes()
        self.assertEqual(self.scan(verify_content=True)["partitions"][0]["status"],
                         "interrupted_publication")
        self.assertEqual(part.read_bytes(), before)
        self.assertFalse((self.folder / "manifest.json").exists())

    def test_interrupted_staging_preserved(self):
        (self.folder / "staging").mkdir(parents=True)
        f = self.folder / "staging/partial.csv"
        f.write_bytes(b"partial")
        self.assertEqual(self.scan()["partitions"][0]["status"], "interrupted_acquisition")
        self.assertEqual(f.read_bytes(), b"partial")

    def test_symlink_and_mismatched_manifest_rejected(self):
        csv, m = self.publish()
        data = json.loads(m.read_text())
        data["symbol"] = "GBPUSD"
        m.write_text(json.dumps(data))
        self.assertEqual(self.scan()["partitions"][0]["status"], "invalid_or_unsafe")
        m.unlink()
        m.symlink_to(csv)
        self.assertEqual(self.scan()["partitions"][0]["status"], "invalid_or_unsafe")

    def test_lock_active_and_missing_denied_without_mutation(self):
        with lock(self.guard):
            with self.assertRaises(BlockingIOError):
                self.scan()
        guard = self.guard.with_name(self.guard.name + ".flock")
        guard.unlink()
        with self.assertRaises(FileNotFoundError):
            self.scan()
        self.assertFalse(guard.exists())

    def test_holdout_boundary_rejected(self):
        with self.assertRaises(ValueError):
            audit.inventory(self.base, ["USDJPY"], self.start, date(2025, 2, 1))
