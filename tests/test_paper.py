import unittest
from datetime import datetime,timedelta,timezone
from decimal import Decimal as D
from dataclasses import replace
from autotrader.paper import Quote,Limits,benchmark

def quotes(values):
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    return [Quote(start+timedelta(minutes=i),D(v),D(v)+D(".0001")) for i,v in enumerate(values)]

class PaperTests(unittest.TestCase):
    def test_default_small_account_blocks(self):
        r=benchmark(quotes(["1","1","1.001","1.002","1.003"]),"trend",window=2)
        self.assertEqual(r.trades,0)
        self.assertEqual(r.rejected,1)
        self.assertEqual(r.equity,D(100))
    def test_bid_ask_and_cost(self):
        l=replace(Limits(),minimum=D(1),step=D(1))
        r=benchmark(quotes(["1","1","1.001","1.002","1.003"]),"trend",l,2)
        self.assertEqual(r.trades,1)
        self.assertEqual(r.equity,D("100.0693"))
    def test_halt_on_loss(self):
        l=replace(Limits(),minimum=D(1),step=D(1))
        r=benchmark(quotes(["1","1","1.001","1.002",".8",".7",".6"]),"trend",l,2)
        self.assertTrue(r.halted)
        self.assertEqual(r.trades,1)
    def test_crossed(self):
        with self.assertRaises(ValueError):
            Quote(datetime.now(timezone.utc),D(2),D(1))
    def test_bad_limits(self):
        with self.assertRaises(ValueError):
            Limits(leverage=D(0))
    def test_spread_rejection(self):
        l=replace(Limits(),minimum=D(1),step=D(1),max_spread=D(0))
        r=benchmark(quotes(["1","1","1.001","1.002","1.003"]),"trend",l,2)
        self.assertEqual(r.trades,0)
