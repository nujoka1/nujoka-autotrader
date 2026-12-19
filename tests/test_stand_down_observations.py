import unittest
from dataclasses import replace
from decimal import Decimal as D
from autotrader.stand_down_observations import ObservationStamp, EquityObservation, CostObservation, amount
from autotrader.stand_down_baselines import EquityBaseline, CostBaseline, qualify

HASH="a"*64
T=86400000

class StandDownObservationTests(unittest.TestCase):
    def setUp(self):
        self.stamp=ObservationStamp("fixture",1,T,T,HASH)
        self.equity=EquityObservation(self.stamp,D("100"),True,True)
        self.cost=CostObservation(self.stamp,"fill1",1000,D(".2"),HASH)

    def test_numeric_contract(self):
        for value in (1,True,1.0,D("NaN"),D("Infinity"),D("1e13"),D("1e-13")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                amount(value)
        amount(D("-100"))
        amount(D("1000000000000"))

    def test_stamp_contract(self):
        for changes in ({"sequence":True},{"observed_ms":T+1},{"source_sha256":"A"*64},{"account_id":"bad/id"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.stamp,**changes)

    def test_equity_contract(self):
        self.assertEqual(replace(self.equity,equity_usd=D("-1")).equity_usd,D("-1"))
        self.assertFalse(self.equity.trading_authorized)
        with self.assertRaises(ValueError):
            replace(self.equity,includes_unrealized=1)

    def test_cost_contract(self):
        for changes in ({"units":0},{"units":True},{"cost_usd":D("-1")},{"definition_sha256":"bad"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.cost,**changes)
        self.assertFalse(self.cost.trading_authorized)

    def test_equity_baseline(self):
        baseline=EquityBaseline("fixture",T,D(100),D(110),T,HASH)
        for changes in ({"day_start_ms":T+1},{"peak_equity":D(99)},{"day_start_equity":D(0)},{"available_ms":T-1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(baseline,**changes)

    def test_cost_baseline(self):
        baseline=CostBaseline("fixture",HASH,D(".0002"),20,0,T-1,T,HASH)
        for changes in ({"cost_per_unit":D(0)},{"sample_count":0},{"window_end_ms":0},{"available_ms":T-2}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(baseline,**changes)

    def test_freshness(self):
        for now,expected in ((T-1,"stale_or_future"),(T+2000,"qualified"),(T+2001,"stale_or_future")):
            self.assertEqual(qualify(self.equity,now,account_id="fixture"),expected)
        future=replace(self.equity,stamp=replace(self.stamp,available_ms=T+1))
        self.assertEqual(qualify(future,T,account_id="fixture"),"stale_or_future")

    def test_context_and_flags(self):
        self.assertEqual(qualify(self.equity,T,account_id="other"),"account_mismatch")
        self.assertEqual(qualify(self.equity,T,account_id="fixture",max_age_ms=True),"invalid_context")
        self.assertEqual(qualify(replace(self.equity,includes_unrealized=False),T,account_id="fixture"),"incomplete_equity")
        self.assertEqual(qualify(replace(self.equity,cash_flows_reconciled=False),T,account_id="fixture"),"unreconciled_cash_flows")

    def test_sequence(self):
        for obs,expected in (
            (self.equity,"duplicate"),
            (replace(self.equity,equity_usd=D(99)),"sequence_conflict"),
            (replace(self.equity,stamp=replace(self.stamp,sequence=0)),"observation_regression"),
            (replace(self.equity,stamp=replace(self.stamp,sequence=3)),"sequence_gap"),
            (replace(self.equity,stamp=replace(self.stamp,sequence=2)),"qualified"),
        ):
            self.assertEqual(qualify(obs,T,account_id="fixture",previous=self.equity),expected)

    def test_cost_identity(self):
        next_cost=replace(self.cost,stamp=replace(self.stamp,sequence=2))
        self.assertEqual(qualify(next_cost,T,account_id="fixture",previous=self.cost),"execution_identity_reused")
        self.assertEqual(qualify(replace(next_cost,execution_id="fill2"),T,account_id="fixture",previous=self.cost),"qualified")
