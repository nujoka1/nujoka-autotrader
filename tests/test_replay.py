import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from autotrader.replay import Bar, replay

def bars(values):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [Bar(start + timedelta(minutes=i), Decimal(v)) for i, v in enumerate(values)]

class ReplayTests(unittest.TestCase):
    def test_warmup(self):
        self.assertEqual([x.direction for x in replay(bars([1,2,3,4,5]))], [0,0,0,0,1])
    def test_downtrend(self):
        self.assertEqual(replay(bars([5,4,3,2,1]))[-1].direction, -1)
    def test_flat(self):
        self.assertEqual(replay(bars([1]*5))[-1].direction, 0)
    def test_prefix_invariance(self):
        data = bars([1,2,3,4,5,1,2])
        self.assertEqual(replay(data[:5]), replay(data)[:5])
    def test_duplicates(self):
        data = bars([1,2])
        with self.assertRaises(ValueError):
            replay([data[0],data[0]])
    def test_reverse(self):
        with self.assertRaises(ValueError):
            replay(reversed(bars([1,2])))
    def test_bad_windows(self):
        with self.assertRaises(ValueError):
            replay([], 5, 3)
    def test_invalid_price(self):
        with self.assertRaises(ValueError):
            bars(['NaN'])
    def test_naive_time(self):
        with self.assertRaises(ValueError):
            Bar(datetime(2026,1,1), Decimal('1'))
    def test_repeatable(self):
        data = bars([1,2,3,4,5])
        self.assertEqual(replay(data), replay(data))
