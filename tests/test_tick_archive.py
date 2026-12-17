import json
import lzma
import struct
import tempfile
import unittest
from pathlib import Path
from datetime import timedelta
from autotrader.tick_archive import archive_hour, utc_hour, hours

H=utc_hour("2016-12-01T00:00:00+00:00")
B=lzma.compress(struct.pack(">IIIff",1,100010,100000,1.,1.))
def fetch(hour):
    return "test-fixture",B

class ArchiveTests(unittest.TestCase):
    def test_download_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            s,m=archive_hour(root,H,fetch)
            self.assertEqual((s,m["ticks"]),("downloaded",1))
            self.assertEqual(archive_hour(root,H,lambda _:self.fail("network on resume"))[0],"reused")
    def test_corrupt_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            archive_hour(root,H,fetch)
            p=next(root.rglob("*.json"))
            m=json.loads(p.read_text())
            m["sha256"]="invalid"
            p.write_text(json.dumps(m))
            with self.assertRaises(ValueError):
                archive_hour(root,H,fetch)
    def test_orphan(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            archive_hour(root,H,fetch)
            next(root.rglob("*.json")).unlink()
            self.assertEqual(archive_hour(root,H,fetch)[0],"recovered")
    def test_bounds(self):
        self.assertEqual(list(hours(H,H+timedelta(hours=2))),[H,H+timedelta(hours=1)])
        with self.assertRaises(ValueError):
            utc_hour("2016-12-01T00:01:00Z")
        with self.assertRaises(ValueError):
            list(hours(H,H))
