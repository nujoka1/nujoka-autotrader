import unittest
from autotrader.candle_backtest import validate_candles,sensitivity
def row(t):
    return dict(timestamp=t,open=100000,high=100010,low=99990,close=100001,volume=1)
class CandleTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(len(validate_candles([row(0),row(900000)],0,1800000)),2)
    def test_gap(self):
        with self.assertRaises(ValueError):
            validate_candles([row(0),row(1800000)],0,2700000)
    def test_end_excluded(self):
        with self.assertRaises(ValueError):
            validate_candles([row(900000)],0,900000)
    def test_bad_ohlc(self):
        with self.assertRaises(ValueError):
            validate_candles([dict(row(0),high=1)],0,900000)
    def test_flat(self):
        reports=sensitivity([row(i*900000) for i in range(30)],0,27000000)
        self.assertEqual(set(reports),{0,10,20,30})
        self.assertTrue(all(r.intervals==0 for rr in reports.values() for r in rr))
