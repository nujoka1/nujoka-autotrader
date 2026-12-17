import unittest
from dataclasses import replace
from decimal import Decimal as D
from autotrader.risk_gate import Policy,Snapshot,assess

def snapshot():
    return Snapshot(D(1000),D(1000),D(1000),D(1000),D("1.05"),D("1.0501"),D(100),D(100),D(10000),D(".05"),D(".001"),D(".0001"),10000,9900,9900,True,True,False,True)

class RiskGateTests(unittest.TestCase):
    def test_valid_hypothetical(self):
        r=assess(snapshot())
        self.assertTrue(r.allowed)
        self.assertLessEqual(r.planned_loss,D("2.5"))
        self.assertLessEqual(r.estimated_margin,D(500))
    def test_small_account(self):
        s=replace(snapshot(),equity=D(100),day_start_equity=D(100),peak_equity=D(100),free_margin=D(100),minimum_units=D(1000),step_units=D(1000))
        self.assertFalse(assess(s).allowed)
    def test_fail_closed(self):
        for k,v in (("demo",False),("reconciled",False),("halted",True),("flat",False)):
            self.assertFalse(assess(replace(snapshot(),**{k:v})).allowed)
    def test_clock(self):
        for k,v in (("quote_ms",0),("account_ms",0),("quote_ms",10001)):
            self.assertEqual(assess(replace(snapshot(),**{k:v})).reason,"stale_or_future_state")
    def test_daily_loss(self):
        s=replace(snapshot(),equity=D(990),free_margin=D(990))
        self.assertEqual(assess(s).reason,"daily_loss")
    def test_drawdown(self):
        s=replace(snapshot(),peak_equity=D(1100))
        self.assertEqual(assess(s).reason,"drawdown")
    def test_spread(self):
        self.assertEqual(assess(replace(snapshot(),ask=D("1.051"))).reason,"spread")
    def test_nan(self):
        self.assertEqual(assess(replace(snapshot(),equity=D("NaN"))).reason,"invalid_numeric")
    def test_invalid_policy(self):
        with self.assertRaises(ValueError):
            Policy(risk_fraction=D(".02"))
    def test_loss_buffer(self):
        s=replace(snapshot(),equity=D("990.1"),free_margin=D("990.1"))
        self.assertFalse(assess(s).allowed)
