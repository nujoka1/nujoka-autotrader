import unittest
from dataclasses import replace
from decimal import Decimal as D
from autotrader.stand_down_observations import ObservationStamp, EquityObservation, CostObservation
from autotrader.stand_down_baselines import EquityBaseline, DAY_MS
from autotrader.stand_down_equity import assess_equity

H="a"*64
T=DAY_MS+1000

class EquityMonitoringTests(unittest.TestCase):
    def setUp(self):
        self.stamp=ObservationStamp("fixture",1,T,T,H)
        self.obs=EquityObservation(self.stamp,D(100),True,True)
        self.base=EquityBaseline("fixture",DAY_MS,D(100),D(100),DAY_MS,H)

    def assess(self, equity, baseline=None):
        return assess_equity(replace(self.obs,equity_usd=D(equity)),baseline or self.base,T)

    def test_daily_boundary(self):
        self.assertFalse(self.assess("99.0001").stand_down_required)
        self.assertEqual(self.assess("99").reasons,("daily_loss",))
        self.assertEqual(self.assess("98.9999").daily_loss,D(".010001"))

    def test_drawdown_boundary(self):
        base=replace(self.base,peak_equity=D(105),day_start_equity=D(99))
        self.assertFalse(self.assess("99.7501",base).stand_down_required)
        self.assertEqual(self.assess("99.75",base).reasons,("drawdown",))
        self.assertEqual(self.assess("99.75",base).drawdown,D(".05"))

    def test_insolvency(self):
        for value in ("0","-5"):
            result=self.assess(value)
            self.assertEqual(result.reasons,("nonpositive_equity","daily_loss","drawdown"))
            self.assertTrue(result.stand_down_required)
            self.assertFalse(result.trading_authorized)

    def test_new_peak(self):
        result=self.assess("110")
        self.assertEqual(result.observed_peak,D(110))
        self.assertEqual(result.drawdown,D(0))
        self.assertEqual(result.daily_loss,D(0))
        self.assertFalse(result.trading_authorized)

    def test_future_baseline(self):
        result=self.assess("100",replace(self.base,available_ms=T+1))
        self.assertEqual(result.reasons,("baseline_not_available_at_observation",))

    def test_rollover(self):
        stamp=replace(self.stamp,observed_ms=2*DAY_MS,available_ms=2*DAY_MS)
        result=assess_equity(replace(self.obs,stamp=stamp),self.base,2*DAY_MS)
        self.assertEqual(result.reasons,("utc_day_baseline_mismatch",))
        self.assertTrue(result.stand_down_required)

    def test_peak_regression(self):
        previous=replace(self.obs,equity_usd=D(110))
        current=replace(self.obs,stamp=replace(self.stamp,sequence=2))
        result=assess_equity(current,self.base,T,previous=previous)
        self.assertEqual(result.reasons,("peak_baseline_regression",))

    def test_invalid_observation_type(self):
        cost=CostObservation(self.stamp,"fill1",1000,D(".2"),H)
        for value in (None,cost):
            result=assess_equity(value,self.base,T)
            self.assertEqual(result.reasons,("invalid_equity_observation",))
            self.assertTrue(result.stand_down_required)

    def test_duplicate_and_stale(self):
        self.assertEqual(assess_equity(self.obs,self.base,T,previous=self.obs).reasons,("duplicate",))
        self.assertEqual(assess_equity(self.obs,self.base,T+2001).reasons,("stale_or_future",))
