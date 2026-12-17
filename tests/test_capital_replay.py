import unittest
from decimal import Decimal as D
from autotrader.capital_replay import Account,replay_capital
from autotrader.tick_execution import Tick,Intent

class CapitalTests(unittest.TestCase):
    def quotes(self):
        return [Tick(0,105000,105001),Tick(100,105000,105001),Tick(200,105300,105301),Tick(400,105300,105301)]
    def test_small_account(self):
        r=replay_capital(self.quotes(),[Intent(0,1,100,200)])
        self.assertEqual(r["balance_usd"],"100")
        self.assertEqual(r["rejections"]["minimum_exceeds_budget"],1)
        self.assertFalse(r["trades"])
    def test_exact_pnl(self):
        r=replay_capital(self.quotes(),[Intent(0,1,100,200)],Account(D(10000),D(100),D(100)))
        trade=r["trades"][0]
        self.assertEqual(D(trade["net_usd"]),D(trade["units"])*D(292)/100000)
        self.assertGreater(D(r["balance_usd"]),D(10000))
        self.assertFalse(r["open_position"])
    def test_open_mark(self):
        r=replay_capital(self.quotes()[:2],[Intent(0,1,100,200)],Account(D(10000),D(100),D(100)))
        self.assertTrue(r["open_position"])
        self.assertLess(D(r["equity_usd"]),D(r["balance_usd"]))
        self.assertGreater(D(r["max_drawdown_usd"]),0)
    def test_reverse(self):
        with self.assertRaises(ValueError):
            replay_capital(self.quotes()[::-1],[])
    def test_gap_loss(self):
        ticks=[Tick(0,105000,105001),Tick(100,105000,105001),Tick(200,104800,104801),Tick(400,100000,100001)]
        r=replay_capital(ticks,[Intent(0,1,100,200)],Account(D(10000),D(100),D(100)))
        self.assertTrue(r["halted"])
        self.assertGreater(D(r["max_drawdown_fraction"]),D(".01"))
    def test_future(self):
        self.assertEqual(replay_capital(self.quotes(),[Intent(1000,1,100,200)])["future_signals"],1)
