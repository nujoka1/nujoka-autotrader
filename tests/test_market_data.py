import unittest
from dataclasses import replace
from datetime import timezone
from decimal import Decimal
from autotrader.market_data import SpotSnapshot, normalize, read_quotes

S = SpotSnapshot(1, 1705320000123, 110000, 110002)

class FakeSource:
    def __init__(self, rows):
        self.rows = rows
    def snapshots(self):
        return iter(self.rows)

class MarketDataTests(unittest.TestCase):
    def test_normalization(self):
        q = normalize(S,1)
        self.assertEqual(q.bid,Decimal("1.1"))
        self.assertEqual(q.ask,Decimal("1.10002"))
        self.assertEqual(q.time.tzinfo,timezone.utc)
        self.assertEqual(q.time.microsecond,123000)
    def test_wrong_symbol(self):
        with self.assertRaises(ValueError):
            normalize(S,2)
    def test_crossed_quote(self):
        with self.assertRaises(ValueError):
            normalize(replace(S,ask=109999),1)
    def test_missing_side(self):
        with self.assertRaises(ValueError):
            normalize(replace(S,bid=0),1)
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            list(read_quotes(FakeSource([S,S]),1))
    def test_bounded(self):
        self.assertEqual(len(list(read_quotes(FakeSource([S,S]),1,limit=1))),1)
    def test_bad_limit(self):
        with self.assertRaises(ValueError):
            list(read_quotes(FakeSource([]),1,limit=0))
    def test_timestamp_overflow(self):
        with self.assertRaises(ValueError):
            normalize(replace(S,timestamp_ms=10**30),1)
