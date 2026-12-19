"""Hypothetical capital matrix; no broker or market data."""
import unittest
from decimal import Decimal as D
from dataclasses import replace
from autotrader.risk_gate import Snapshot, Policy, assess


def snapshot(equity, stop):
    e = D(equity)
    return Snapshot(e,e,e,e,D("1.10000"),D("1.10002"),
                    D(1000),D(1000),D(100000),D(".0333333333"),
                    D(stop)/10000,D(".00015"),10000,10000,10000,
                    reconciled=True,demo=True,halted=False,flat=True)


class CapitalMatrixTests(unittest.TestCase):
    def test_capital_and_stop_matrix(self):
        p = Policy()
        for capital in (100,500,1000,5000,10000):
            for stop in (10,20,30,50):
                with self.subTest(capital=capital,stop=stop):
                    s = snapshot(capital,stop)
                    r = assess(s,p)
                    if not r.allowed:
                        self.assertEqual(r.units,D(0))
                        continue
                    self.assertGreaterEqual(r.units,s.minimum_units)
                    self.assertEqual(r.units%s.step_units,D(0))
                    self.assertLessEqual(r.units,p.max_units)
                    self.assertLessEqual(r.units,s.broker_max_units)
                    self.assertLessEqual(r.units*s.ask,s.equity*p.max_leverage)
                    self.assertLessEqual(r.estimated_margin,s.free_margin*(1-p.margin_reserve_fraction))
                    self.assertLessEqual(r.planned_loss,s.equity*p.risk_fraction)
                    self.assertEqual(r.planned_loss,r.units*(s.stop_distance+s.ask-s.bid+s.extra_cost_per_unit))

    def test_small_account_rejects_minimum(self):
        for capital in (100,500,1000):
            r = assess(snapshot(capital,10))
            self.assertFalse(r.allowed)
            self.assertEqual(r.reason,"minimum_exceeds_budget")

    def test_positive_control(self):
        r = assess(snapshot(10000,20))
        self.assertTrue(r.allowed)
        self.assertGreater(r.units,D(0))

    def test_account_and_loss_boundaries(self):
        s = snapshot(10000,10)
        for changed, reason in (
            (replace(s,demo=False),"account_gate"),
            (replace(s,flat=False),"account_gate"),
            (replace(s,halted=True),"account_gate"),
            (replace(s,reconciled=False),"account_gate"),
            (replace(s,account_ms=7999),"stale_or_future_state"),
            (replace(s,equity=D(9900),free_margin=D(9900)),"daily_loss"),
            (replace(s,peak_equity=D(11000)),"drawdown"),
        ):
            with self.subTest(reason=reason):
                r=assess(changed)
                self.assertFalse(r.allowed)
                self.assertEqual(r.reason,reason)
                self.assertEqual(r.units,D(0))
