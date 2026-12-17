import unittest
from datetime import date,datetime,timezone
from autotrader.calendar_audit import classify
from autotrader.candle_store import EPOCH

def minute(y,m,d):
    return (datetime(y,m,d,tzinfo=timezone.utc)-EPOCH).days*1440

class CalendarTests(unittest.TestCase):
    def test_saturday(self):
        r=classify({minute(2016,12,3)},date(2016,12,3),date(2016,12,3))
        self.assertEqual(r["gap_counts"]["weekend_core"],1439)
        self.assertEqual(r["gap_counts"]["weekday_or_boundary"],0)
        self.assertFalse(r["calendar_reconciled"])
    def test_weekday(self):
        r=classify(set(),date(2016,12,2),date(2016,12,2))
        self.assertEqual(r["gap_counts"]["weekday_or_boundary"],1440)
    def test_boundary(self):
        r=classify(set(),date(2016,12,2),date(2016,12,4))
        self.assertEqual(r["gap_counts"],{"weekend_core":1440,"weekday_or_boundary":2880})
        self.assertEqual(len(r["intervals"]),3)
    def test_outside(self):
        with self.assertRaises(ValueError):
            classify({0},date(2016,12,3),date(2016,12,3))
