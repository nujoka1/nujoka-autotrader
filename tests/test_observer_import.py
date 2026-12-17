import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from autotrader.observer_import import parse_sample,import_samples

DAY=date(2026,12,14)
S="EUR/USD   Bid 1.06785   Ask 1.06797   Spread 1.2 pips   08:30:00 UTC | Demo observation only"

class ObserverImportTests(unittest.TestCase):
    def test_sample(self):
        q=parse_sample(S,DAY)
        self.assertEqual(q.time,datetime(2026,12,14,8,30,tzinfo=timezone.utc))
        self.assertEqual(q.bid,Decimal("1.06785"))
    def test_date_required(self):
        with self.assertRaises(ValueError):
            parse_sample(S,None)
    def test_spread(self):
        with self.assertRaises(ValueError):
            parse_sample(S.replace("1.2 pips","9.9 pips"),DAY)
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            list(import_samples([S,S],DAY))
    def test_status_not_quote(self):
        with self.assertRaises(ValueError):
            parse_sample("Waiting for a fresh broker tick",DAY)
    def test_gap_retained(self):
        q=list(import_samples([S,S.replace("08:30","08:35")],DAY))
        self.assertEqual((q[1].time-q[0].time).total_seconds(),300)
