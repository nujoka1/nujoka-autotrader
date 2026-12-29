import tempfile
import unittest
from pathlib import Path
from autotrader.warehouse import batches,integer_price,convert
from datetime import date

class WarehouseTests(unittest.TestCase):
    def test_exact_price(self):
        self.assertEqual(integer_price("1.05903"),105903)
        with self.assertRaises(ValueError):
            integer_price("1.059031")
    def test_batches(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.csv"
            p.write_text("DateTime,Bid,Ask,Volume\n20161201 00:00:00.156,1.05903,1.05906,1120000\n")
            rows=list(batches(p,1))
            self.assertEqual(rows[0][0][1:],(105903,105906,1120000))
            self.assertEqual(rows[0][0][0].utcoffset().total_seconds(),0)
    def test_timezone_gate(self):
        with self.assertRaises(ValueError):
            convert(Path("missing"),Path("missing"),date(2016,12,1),date(2016,12,31))
    def test_roundtrip(self):
        from unittest.mock import patch
        from autotrader.qdm_bulk import validate
        import json
        try:
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest("optional pyarrow unavailable")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            raw=root/"raw/2016/12"
            raw.mkdir(parents=True)
            source=raw/"ticks.csv"
            source.write_text("DateTime,Bid,Ask,Volume\n20161201 00:00:00.156,1.05903,1.05906,1120000\n")
            start,stop=date(2016,12,1),date(2016,12,31)
            (raw/"manifest.json").write_text(json.dumps({"start":str(start),"end_inclusive":str(stop),"validation":validate(source,start,stop)}))
            with patch("autotrader.warehouse.shutil.disk_usage",return_value=type("Usage",(),{"free":200*1024**3})()):
                self.assertEqual(convert(raw,root/"out/2016/12",start,stop,True),"converted")
                self.assertEqual(convert(raw,root/"out/2016/12",start,stop,True),"reused")
            self.assertEqual(pq.read_table(root/"out/2016/12"/"ticks.parquet")["bid_points"].to_pylist(),[105903])
            (root/"out/2016/12"/"ticks.parquet").write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                convert(raw,root/"out/2016/12",start,stop,True)
