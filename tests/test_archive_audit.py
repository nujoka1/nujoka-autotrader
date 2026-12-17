import tempfile
import unittest
from pathlib import Path
from datetime import timedelta
import lzma
import struct
from autotrader.archive_audit import audit
from autotrader.tick_archive import archive_hour,utc_hour
H=utc_hour("2016-12-01T00:00:00Z")
class AuditTests(unittest.TestCase):
    def test_missing_and_valid(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            archive_hour(root,H,lambda _:("fixture",lzma.compress(struct.pack(">IIIff",1,100010,100000,1.,1.))))
            r=audit(root,H,H+timedelta(hours=2))
            self.assertEqual(r["counts"]["verified"],1)
            self.assertEqual(r["counts"]["missing"],1)
            self.assertFalse(r["calendar_reconciled"])
            next(root.rglob("*.bi5")).write_bytes(b"corrupt")
            self.assertEqual(audit(root,H,H+timedelta(hours=1))["counts"]["invalid"],1)
    def test_orphan(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            archive_hour(root,H,lambda _:("fixture",lzma.compress(struct.pack(">IIIff",1,100010,100000,1.,1.))))
            next(root.rglob("*.json")).unlink()
            self.assertEqual(audit(root,H,H+timedelta(hours=1))["counts"]["orphan"],1)
