import tempfile
import unittest
import json
from pathlib import Path
from datetime import date
from unittest.mock import patch
from autotrader.process_history import process,lock,publish

class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.roots=[Path(self.tmp.name)/x for x in ("raw","w","c","out")]
        self.start=date(2016,12,1)
        self.end=date(2017,2,1)
    def test_not_ready(self):
        self.assertEqual(process(self.start,self.end,*self.roots,utc_confirmed=True,emit=lambda x:None),0)
    def test_utc_required(self):
        with self.assertRaises(ValueError):
            process(self.start,self.end,*self.roots)
    def test_reserved_period(self):
        with self.assertRaises(ValueError):
            process(date(2025,1,1),date(2025,2,1),*self.roots,utc_confirmed=True,experiment=True)
    def test_lock_conflict(self):
        path=self.roots[1]/".warehouse.lock"
        with lock(path):
            with self.assertRaises(BlockingIOError):
                process(self.start,self.end,*self.roots,utc_confirmed=True)
            self.assertTrue(path.with_name(path.name+".flock").exists())
        self.assertFalse(path.exists())
    def test_publish_no_overwrite(self):
        p=self.roots[3]/"test.json"
        publish(p,{"x":1})
        with self.assertRaises(FileExistsError):
            publish(p,{"x":2})
        self.assertEqual(json.loads(p.read_text()),{"x":1})
    def test_resume_and_limit(self):
        raw,w,c,out=self.roots
        for key in ("2016/12","2017/01"):
            for root in (raw,w,c):
                (root/key).mkdir(parents=True)
            (raw/key/"manifest.json").write_text("{}")
            (w/key/"manifest.json").write_text(json.dumps({"rows":2,"source_sha256":"a","parquet_sha256":"b"}))
            (c/key/"manifest.json").write_text(json.dumps({"ticks":2,"source_sha256":"b"}))
        with patch("autotrader.process_history.convert",return_value="reused"),patch("autotrader.process_history.build",return_value="reused"),patch("autotrader.process_history.shutil.disk_usage",return_value=type("Usage",(),{"free":200*1024**3})()):
            for expected in (1,1,0):
                self.assertEqual(process(self.start,self.end,*self.roots,utc_confirmed=True,emit=lambda x:None),expected)
        self.assertEqual(len(list(out.glob("*.json"))),2)
