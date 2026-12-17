import unittest
from types import SimpleNamespace as S
from autotrader.tick_history import Tick,decode_ticks

class TickHistoryTests(unittest.TestCase):
    def test_newest_first(self):
        rows=[S(timestamp=1000,tick=110000),S(timestamp=10,tick=109999)]
        self.assertEqual(decode_ticks(rows,start_ms=900,end_ms=1000,has_more=False),(Tick(990,109999),Tick(1000,110000)))
    def test_truncated(self):
        with self.assertRaises(ValueError):
            decode_ticks([],start_ms=0,end_ms=1000,has_more=True)
    def test_outside_range(self):
        with self.assertRaises(ValueError):
            decode_ticks([S(timestamp=1001,tick=1)],start_ms=0,end_ms=1000,has_more=False)
    def test_negative_delta(self):
        with self.assertRaises(ValueError):
            decode_ticks([S(timestamp=1000,tick=1),S(timestamp=-1,tick=1)],start_ms=0,end_ms=1000,has_more=False)
    def test_invalid_range(self):
        with self.assertRaises(ValueError):
            decode_ticks([],start_ms=0,end_ms=604800001,has_more=False)
