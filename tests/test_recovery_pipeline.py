"""PyArrow-required recovery integration using only temporary synthetic data."""
import importlib.util
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from autotrader.qdm_bulk import validate
from autotrader.process_history import process,lock
from autotrader.calendar_audit import audit_month

class RecoveryPipeline(unittest.TestCase):
    def setUp(self):
        if importlib.util.find_spec("pyarrow") is None:
            if os.environ.get("REQUIRE_WAREHOUSE")=="1":
                self.fail("required pyarrow missing")
            self.skipTest("optional pyarrow unavailable")
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root=Path(d.name)
        self.roots=[root/x for x in ("raw","warehouse","candles","reports")]
        self.start=date(2016,12,1)
        self.stop=date(2016,12,31)
        self.end=date(2017,1,1)
        raw=self.roots[0]/"2016/12"
        raw.mkdir(parents=True)
        p=raw/"ticks.csv"
        p.write_text("DateTime,Bid,Ask,Volume\n20161201 00:00:00.000,1.05000,1.05001,100\n20161201 00:01:00.000,1.05002,1.05003,100\n")
        (raw/"manifest.json").write_text(json.dumps({"start":str(self.start),"end_inclusive":str(self.stop),"validation":validate(p,self.start,self.stop)}))
        patcher=patch("autotrader.process_history.shutil.disk_usage",return_value=type("Usage",(),{"free":200*1024**3})())
        patcher.start()
        self.addCleanup(patcher.stop)
    def run_pipeline(self):
        return process(self.start,self.end,*self.roots,utc_confirmed=True,emit=lambda x:None)
    def test_checkpoint_reuse_and_corruption(self):
        self.assertEqual(self.run_pipeline(),1)
        path=self.roots[3]/"2016-12.json"
        original=path.read_bytes()
        self.assertEqual(self.run_pipeline(),0)
        self.assertEqual(path.read_bytes(),original)
        with (self.roots[2]/"2016/12/1_mid.csv").open("a") as f:
            f.write("corrupt\n")
        with self.assertRaises(ValueError):
            self.run_pipeline()
        self.assertEqual(path.read_bytes(),original)
    def test_resume_after_candle_failure(self):
        with patch("autotrader.process_history.build",side_effect=RuntimeError("injected")):
            with self.assertRaisesRegex(RuntimeError,"injected"):
                self.run_pipeline()
        self.assertTrue((self.roots[1]/"2016/12/manifest.json").exists())
        self.assertFalse((self.roots[3]/"2016-12.json").exists())
        self.assertEqual(self.run_pipeline(),1)
    def test_row_parity_and_corruption(self):
        self.run_pipeline()
        raw,w=self.roots[:2]
        result=audit_month(raw/"2016/12",w/"2016/12",self.start,self.stop)
        self.assertTrue(result["row_parity"])
        self.assertFalse(result["calendar_reconciled"])
        with (w/"2016/12/ticks.parquet").open("ab") as f:
            f.write(b"corrupt")
        with self.assertRaises(ValueError):
            audit_month(raw/"2016/12",w/"2016/12",self.start,self.stop)
    def test_concurrent_writer_rejected(self):
        with lock(self.roots[1]/".warehouse.lock"):
            with self.assertRaises(BlockingIOError):
                self.run_pipeline()
        self.assertEqual(self.run_pipeline(),1)
