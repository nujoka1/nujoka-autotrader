import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from autotrader.qdm_bulk import validate,recover_publication,quarantine_staging,acquire

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.first=date(2016,12,1)
        self.last=date(2016,12,31)
        self.folder=self.root/"2016/12"
        self.folder.mkdir(parents=True)
    def prepare(self):
        p=self.folder/"ticks.csv"
        p.write_text("DateTime,Bid,Ask,Volume\n20161201 00:00:00.156,1.05903,1.05906,1120000\n")
        m={"start":str(self.first),"end_inclusive":str(self.last),"validation":validate(p,self.first,self.last)}
        (self.folder/"manifest.json.part").write_text(json.dumps(m))
        return p
    def test_quarantine(self):
        p=self.folder/"staging"
        p.mkdir()
        (p/"partial.csv").write_text("partial")
        q=quarantine_staging(self.folder)
        self.assertFalse(p.exists())
        self.assertEqual((q/"staging/partial.csv").read_text(),"partial")
    def test_recover_publication(self):
        self.prepare()
        self.assertTrue(recover_publication(self.folder,self.first,self.last))
        self.assertEqual(acquire(None,self.root,self.first,self.last),"reused")
    def test_corrupt_partial_not_promoted(self):
        p=self.prepare()
        p.write_text("corrupted")
        with self.assertRaises(ValueError):
            recover_publication(self.folder,self.first,self.last)
        self.assertFalse((self.folder/"manifest.json").exists())
    def test_missing_manifest_remains_blocked(self):
        self.prepare()
        (self.folder/"manifest.json.part").unlink()
        with self.assertRaises(ValueError):
            acquire(None,self.root,self.first,self.last)
