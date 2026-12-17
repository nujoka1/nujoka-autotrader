import unittest
from datetime import timedelta
from decimal import Decimal as D
from autotrader.tick_archive import utc_hour
from autotrader.paper import Quote
from autotrader.tick_candles import aggregate

H=utc_hour("2016-12-01T00:00:00Z")
def q(m,p):
    return Quote(H+timedelta(minutes=m),D(p),D(p)+D("0.0001"))
class CandleTests(unittest.TestCase):
    def test_ohlc_and_gaps(self):
        a=list(aggregate([q(0,"1.1"),q(1,"1.2"),q(2,"1.05"),q(30,"1.3")]))
        self.assertEqual((a[0].open,a[0].high,a[0].low,a[0].close,a[0].ticks),(D("1.1"),D("1.2"),D("1.05"),D("1.05"),3))
        self.assertEqual(len(a),2)
        self.assertEqual(a[1].timestamp,H+timedelta(minutes=30))
    def test_sides(self):
        self.assertEqual(next(aggregate([q(0,"1.1")],side="mid")).close,D("1.10005"))
        self.assertEqual(next(aggregate([q(0,"1.1")],side="ask")).close,D("1.1001"))
    def test_order(self):
        with self.assertRaises(ValueError):
            list(aggregate([q(1,"1.1"),q(0,"1.1")]))
    def test_period(self):
        with self.assertRaises(ValueError):
            list(aggregate([],2))
