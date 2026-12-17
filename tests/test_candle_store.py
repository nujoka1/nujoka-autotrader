import unittest
from datetime import date, timedelta
from autotrader.candle_store import derive,coverage,EPOCH
class CandleStoreTests(unittest.TestCase):
    def test_exact_mid_and_gaps(self):
        out=[]
        n,seen=derive([(EPOCH,100,101),(EPOCH+timedelta(seconds=1),102,103),(EPOCH+timedelta(minutes=2),99,100)],lambda k,v:out.append((k,v)))
        self.assertEqual(n,3)
        self.assertEqual(seen,{0,2})
        self.assertEqual([v for k,v in out if k==(1,"mid")],[[0,201,205,201,205,2],[2,199,199,199,199,1]])
        self.assertEqual(sum(v[5] for k,v in out if k==(1440,"ask")),3)
    def test_reverse(self):
        with self.assertRaises(ValueError):
            derive([(EPOCH+timedelta(seconds=1),100,101),(EPOCH,100,101)],lambda k,v:None)
    def test_coverage(self):
        r=coverage({0,2},date(1970,1,1),date(1970,1,1))
        self.assertEqual(r["unobserved_minutes"],1438)
        self.assertEqual(r["unclassified_gaps_epoch_minutes"],[[1,2],[3,1440]])
        self.assertFalse(r["calendar_reconciled"])
    def test_outside(self):
        with self.assertRaises(ValueError):
            coverage({1440},date(1970,1,1),date(1970,1,1))
