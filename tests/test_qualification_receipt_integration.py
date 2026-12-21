import os
import unittest
from datetime import timedelta
from unittest.mock import patch
import test_data_qualification as fixtures
from autotrader import qualification_receipt as q, warehouse, candle_store


class ReceiptIntegrationTests(unittest.TestCase):
    def setUp(self):
        try:
            import pyarrow
        except ImportError:
            if os.environ.get("REQUIRE_WAREHOUSE") == "1":
                self.fail("warehouse dependency required")
            self.skipTest("optional PyArrow unavailable")
        fixture = fixtures.DataQualificationTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.f = fixture
        self.w = fixture.root/"parquet"/"2017"/"03"
        self.c = fixture.root/"candles"/"2017"/"03"
        with patch("autotrader.warehouse.shutil.disk_usage",
                   return_value=type("Usage", (), {"free": 200*1024**3})()):
            warehouse.convert(fixture.raw,self.w,fixture.first,fixture.last,True)
        candle_store.build(self.w,self.c,fixture.first,fixture.last)
        self.args = (fixture.raw,fixture.ref,fixture.cal,self.w,self.c,fixture.first,fixture.last)
        self.kw = {"revision":"a"*40}

    def test_actual_replay_and_mutated_calendar(self):
        receipt = q.issue(*self.args, **self.kw)
        self.assertEqual(q.verify(receipt,*self.args,**self.kw),receipt)
        self.f.cm.write_bytes(self.f.cm.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"replay mismatch"):
            q.verify(receipt,*self.args,**self.kw)

    def test_actual_candle_corruption(self):
        receipt = q.issue(*self.args, **self.kw)
        path = self.c/"15_mid.csv"
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaises(ValueError):
            q.verify(receipt,*self.args,**self.kw)

    def test_actual_calendar_quarantine(self):
        self.f.write_calendar([(self.f.t,self.f.t+timedelta(minutes=2))])
        with self.assertRaisesRegex(ValueError,"quarantined"):
            q.issue(*self.args,**self.kw)
