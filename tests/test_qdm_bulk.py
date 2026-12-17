import tempfile
import unittest
from pathlib import Path
from datetime import date
from autotrader.qdm_bulk import months,validate

class QdmBulkTests(unittest.TestCase):
    def test_decade(self):
        a=list(months(date(2016,12,1),date(2026,12,1)))
        self.assertEqual(len(a),120)
        self.assertIn((date(2020,2,1),date(2020,2,29)),a)
        self.assertEqual(a[-1][1],date(2026,11,30))
    def test_schema(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.csv"
            p.write_text("DateTime,Bid,Ask,Volume\n20161201 00:00:00.156,1.05903,1.05906,1120000\n")
            result=validate(p,date(2016,12,1),date(2016,12,8))
            self.assertEqual(result["ticks"],1)
            self.assertFalse(result["calendar_reconciled"])
    def test_crossed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.csv"
            p.write_text("DateTime,Bid,Ask,Volume\n20161201 00:00:00.156,1.2,1.1,1\n")
            with self.assertRaises(ValueError):
                validate(p,date(2016,12,1),date(2016,12,8))
    def test_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.csv"
            p.write_text("DateTime,Bid,Ask,Volume\n20161209 00:00:00.000,1.1,1.2,1\n")
            with self.assertRaises(ValueError):
                validate(p,date(2016,12,1),date(2016,12,8))
