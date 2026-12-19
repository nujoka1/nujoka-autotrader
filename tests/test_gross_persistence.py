import tempfile
import unittest
from pathlib import Path
from autotrader.execution_intent import ExecutionIntent
from autotrader.execution_events import ExecutionEvent
from autotrader.fixture_execution_store import FixtureStore
from autotrader.fixture_reconciliation import FlatObservation
from autotrader.gross_reconciliation import GrossObservation

class GrossPersistenceTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path=Path(root.name)/"fixture.db"
        self.intent=ExecutionIntent("a"*64,"candidate","EURUSD",1,1000,100)
    def begin(self,s):
        s.begin(self.intent)
        s.apply(ExecutionEvent("unknown",self.intent.intent_id,"unknown"))
    def inventory(self,oid="gross",units=0):
        return GrossObservation(FlatObservation(oid,self.intent.intent_id,1000,0,0,True),units,units,True)
    def test_net_only_denied_and_gross_replayed(self):
        with FixtureStore(self.path) as s:
            self.begin(s)
            g=self.inventory()
            s.reconcile_flat(g.observation,1000)
            self.assertFalse(s.fresh_gross_flat(1000))
            self.assertEqual(s.reconcile_gross(g,1000),"synthetic_gross_flat_consistent")
            self.assertEqual(s.reconcile_gross(g,1000),"duplicate")
            self.assertTrue(s.fresh_gross_flat(1000))
        with FixtureStore(self.path,recover=True) as s:
            self.assertTrue(s.fresh_gross_flat(1000))
            self.assertFalse(s.fresh_gross_flat(3001))
            self.assertTrue(s.state().halted)
    def test_hedged_and_conflict_denied(self):
        with FixtureStore(self.path) as s:
            self.begin(s)
            self.assertEqual(s.reconcile_gross(self.inventory(units=1000),1000),"gross_exposure")
            self.assertFalse(s.fresh_gross_flat(1000))
            self.assertEqual(s.reconcile_gross(self.inventory(),1000),"invalid_halted")
            self.assertFalse(s.fresh_gross_flat(1000))
        with FixtureStore(self.path,recover=True) as s:
            self.assertFalse(s.fresh_gross_flat(1000))
    def test_corrupt_outcome(self):
        with FixtureStore(self.path) as s:
            self.begin(s)
            s.reconcile_gross(self.inventory(),1000)
            s.db.execute("UPDATE fixture_gross SET outcome='forged'")
        with self.assertRaises(ValueError):
            FixtureStore(self.path,recover=True)
    def test_new_execution_invalidates_inventory(self):
        with FixtureStore(self.path) as s:
            self.begin(s)
            s.reconcile_gross(self.inventory(),1000)
            self.assertTrue(s.fresh_gross_flat(1000))
            s.apply(ExecutionEvent("late",self.intent.intent_id,"fill",100))
            self.assertFalse(s.fresh_gross_flat(1000))

    def test_contradictory_net_veto_survives_restart(self):
        from dataclasses import replace
        with FixtureStore(self.path) as s:
            self.begin(s)
            g=self.inventory()
            s.reconcile_gross(g,1000)
            self.assertTrue(s.fresh_gross_flat(1000))
            obs=replace(g.observation,observation_id="contradiction",observed_ms=1001,pending_orders=1)
            self.assertEqual(s.reconcile_flat(obs,1001),"external_exposure")
            self.assertFalse(s.fresh_gross_flat(1001))
            s.reconcile_gross(self.inventory("later"),1001)
            self.assertFalse(s.fresh_gross_flat(1001))
        with FixtureStore(self.path,recover=True) as s:
            self.assertFalse(s.fresh_gross_flat(1001))
            self.assertTrue(s.state().halted)
