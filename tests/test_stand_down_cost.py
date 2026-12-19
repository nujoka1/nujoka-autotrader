import unittest
from dataclasses import replace
from decimal import Decimal as D
from autotrader.stand_down_observations import ObservationStamp, CostObservation
from autotrader.stand_down_baselines import CostBaseline
from autotrader.stand_down_cost import assess_cost

H="a"*64
T=100000000

class CostMonitoringTests(unittest.TestCase):
    def setUp(self):
        self.base=CostBaseline("fixture",H,D(".0002"),20,T-2000,T-1000,T-1000,H)
        self.rows=tuple(CostObservation(ObservationStamp("fixture",i,T-20+i,T-20+i,H),
                         f"fill{i}",1000,D(".2"),H) for i in range(20))

    def assess(self,rows=None,base=None,**kwargs):
        return assess_cost(self.rows if rows is None else rows,self.base if base is None else base,T,**kwargs)

    def test_threshold(self):
        for cost,status in ((".399999","within_limits"),(".4","breached"),(".400001","breached")):
            result=self.assess(tuple(replace(o,cost_usd=D(cost)) for o in self.rows))
            self.assertEqual(result.status,status)
            self.assertFalse(result.trading_authorized)

    def test_weighted_cost(self):
        rows=(replace(self.rows[0],units=1000,cost_usd=D(".2")),
              replace(self.rows[1],units=9000,cost_usd=D("3.8")))
        result=self.assess(rows,min_samples=2)
        self.assertEqual(result.cost_per_unit,D(".0004"))
        self.assertEqual(result.ratio,D(2))
        self.assertTrue(result.stand_down_required)

    def test_sample_limits(self):
        self.assertEqual(self.assess(self.rows[:-1]).reason,"insufficient_samples")
        self.assertEqual(self.assess(base=replace(self.base,sample_count=19)).reason,"insufficient_samples")
        self.assertEqual(self.assess(min_samples=True).reason,"invalid_window_policy")

    def test_nonconsecutive_duplicate(self):
        rows=self.rows[:-1]+(replace(self.rows[-1],execution_id=self.rows[0].execution_id),)
        self.assertEqual(self.assess(rows).reason,"execution_identity_reused")

    def test_baseline_leakage(self):
        self.assertEqual(self.assess(base=replace(self.base,available_ms=T)).reason,"baseline_not_frozen_before_execution")

    def test_definition_and_account(self):
        for row,reason in ((replace(self.rows[0],definition_sha256="b"*64),"cost_definition_mismatch"),
                           (replace(self.rows[0],stamp=replace(self.rows[0].stamp,account_id="other")),"account_mismatch")):
            self.assertEqual(self.assess((row,)+self.rows[1:]).reason,reason)

    def test_window_and_future(self):
        self.assertEqual(self.assess(window_ms=19).reason,"outside_window_or_future")
        row=replace(self.rows[-1],stamp=replace(self.rows[-1].stamp,available_ms=T+1))
        self.assertEqual(self.assess(self.rows[:-1]+(row,)).reason,"outside_window_or_future")

    def test_sequence_gap(self):
        row=replace(self.rows[-1],stamp=replace(self.rows[-1].stamp,sequence=20))
        self.assertEqual(self.assess(self.rows[:-1]+(row,)).reason,"sequence_gap")

    def test_zero_cost(self):
        result=self.assess(tuple(replace(o,cost_usd=D(0)) for o in self.rows))
        self.assertEqual(result.ratio,D(0))
        self.assertFalse(result.stand_down_required)
        self.assertFalse(result.trading_authorized)
