import unittest
from autotrader.tick_execution import Tick,Intent,Costs,replay

C=Costs(latency_ms=1,slippage_points=2,commission_points=3,max_spread_points=10,entry_expiry_ms=100)

class ExecutionTests(unittest.TestCase):
    def test_long_stop_gap(self):
        r=replay([Tick(0,1000,1002),Tick(1,1000,1002),Tick(2,990,992),Tick(3,980,982)],[Intent(0,1,10,20)],C)
        t=r["trades"][0]
        self.assertEqual((t.entry,t.exit,t.reason,t.net_points),(1004,978,"stop",-29))
    def test_short_target(self):
        r=replay([Tick(1,1000,1002),Tick(2,970,972),Tick(3,965,967)],[Intent(0,-1,10,20)],C)
        t=r["trades"][0]
        self.assertEqual((t.entry,t.exit,t.reason,t.net_points),(998,969,"target",26))
    def test_no_same_timestamp_entry(self):
        r=replay([Tick(0,1000,1002),Tick(0,1000,1002)],[Intent(0,1,10,20)],Costs(latency_ms=0))
        self.assertTrue(r["pending_entry"])
        self.assertFalse(r["open_position"])
    def test_open_mark(self):
        r=replay([Tick(1,1000,1002)],[Intent(0,1,10,20)],C)
        self.assertTrue(r["open_position"])
        self.assertEqual(r["realized_points"],0)
        self.assertEqual(r["marked_points"],-9)
    def test_expiry(self):
        r=replay([Tick(1,1000,1050),Tick(101,1000,1002)],[Intent(0,1,10,20)],C)
        self.assertEqual(r["expired_entries"],1)
        self.assertFalse(r["open_position"])
    def test_order(self):
        with self.assertRaises(ValueError):
            replay([Tick(2,1000,1002),Tick(1,1000,1002)],[],C)
    def test_future(self):
        r=replay([Tick(1,1000,1002)],[Intent(2,1,10,20),Intent(3,1,10,20)],C)
        self.assertEqual(r["future_signals"],2)
    def test_no_same_tick_exit(self):
        r=replay([Tick(1,1000,1002),Tick(2,980,982)],[Intent(0,1,10,20)],C)
        self.assertTrue(r["pending_exit"])
        self.assertFalse(r["trades"])
