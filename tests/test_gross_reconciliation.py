import unittest
from autotrader.execution_intent import ExecutionIntent
from autotrader.execution_events import Exposure
from autotrader.fixture_reconciliation import FlatObservation
from autotrader.gross_reconciliation import GrossObservation, assess_gross_flat

class GrossTests(unittest.TestCase):
    def setUp(self):
        i=ExecutionIntent("a"*64,"candidate","EURUSD",1,1000,100)
        self.state=Exposure(i,state="unknown",halted=True)
        self.obs=FlatObservation("obs",i.intent_id,1000,0,0,True)
    def test_hedged_zero(self):
        self.assertEqual(assess_gross_flat(self.state,GrossObservation(self.obs,1000,1000,True),1000),"gross_exposure")
    def test_incomplete_inventory(self):
        self.assertEqual(assess_gross_flat(self.state,GrossObservation(self.obs,0,0,False),1000),"gross_inventory_incomplete")
    def test_flat_and_stale(self):
        g=GrossObservation(self.obs,0,0,True)
        self.assertEqual(assess_gross_flat(self.state,g,1000),"synthetic_gross_flat_consistent")
        self.assertEqual(assess_gross_flat(self.state,g,3001),"stale_or_future")
        self.assertFalse(g.trading_authorized)
    def test_mismatch(self):
        with self.assertRaises(ValueError):
            GrossObservation(self.obs,1000,0,True)
