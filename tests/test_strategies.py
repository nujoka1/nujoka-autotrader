import unittest
from decimal import Decimal as D
from test_replay import bars
from autotrader.strategies import signals, NAMES
from autotrader.sizing import size_units

class StrategyTests(unittest.TestCase):
    def test_directions(self):
        for name, expected in zip(NAMES, (1,1,-1)):
            with self.subTest(name=name):
                self.assertEqual(signals(bars([1,1,2]), name, 2)[-1].direction, expected)
    def test_prefix(self):
        data = bars([1,2,3,2,1,4])
        for name in NAMES:
            self.assertEqual(signals(data[:4],name,2), signals(data,name,2)[:4])
    def test_warmup(self):
        for name in NAMES:
            self.assertEqual([x.direction for x in signals(bars([1,2]),name,2)], [0,0])
    def test_invalid(self):
        with self.assertRaises(ValueError):
            signals([], "unknown")
    def test_duplicate(self):
        b = bars([1])[0]
        with self.assertRaises(ValueError):
            signals([b,b], "trend")
    def test_small_account_rejected(self):
        self.assertEqual(size_units(*map(D,["100",".0025",".001",".0001","1000","1000","10000"])), D(0))
    def test_round_down(self):
        self.assertEqual(size_units(*map(D,["100",".01",".001","0","100","100","10000"])), D(1000))
    def test_cost_reduces_size(self):
        self.assertEqual(size_units(*map(D,["100",".01",".001",".001","100","100","10000"])), D(500))
    def test_bad_risk(self):
        with self.assertRaises(ValueError):
            size_units(*map(D,["100",".02",".001","0","100","100","10000"]))
