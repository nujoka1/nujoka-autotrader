import tempfile
import unittest
from pathlib import Path
from autotrader.execution_intent import ExecutionIntent
from autotrader.execution_events import ExecutionEvent
from autotrader.fixture_execution_store import FixtureStore
from autotrader.fixture_reconciliation import FlatObservation
from autotrader.gross_reconciliation import GrossObservation
from autotrader.supervisor_health import Clock
from autotrader.supervisor_interlock import persist_halt
from autotrader.supervisor_recovery import assess_recovery

class SupervisorRecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.store=FixtureStore(self.root/"fixture.db")
        self.addCleanup(self.store.close)
        self.intent=ExecutionIntent("a"*64,"candidate","EURUSD",1,1000,200)
        self.store.begin(self.intent)
        self.store.apply(ExecutionEvent("unknown",self.intent.intent_id,"unknown"))
        persist_halt(self.root,"startup")

    def observe(self,oid="obs",stamp=1000,pending=0):
        return self.store.reconcile_gross(GrossObservation(FlatObservation(oid,self.intent.intent_id,stamp,0,pending,True),0,0,True),stamp)

    def assess(self,stamp):
        result=assess_recovery(self.root,self.store,Clock("12345678-1234-1234-1234-123456789abc",stamp,stamp))
        self.assertFalse(result.trading_authorized)
        self.assertFalse(result.flatten_authorized)
        return result

    def test_freshness(self):
        self.assertTrue(self.assess(1000).reconciliation_required)
        self.observe()
        self.assertFalse(self.assess(3000).reconciliation_required)
        self.assertTrue(self.assess(3001).reconciliation_required)
        self.assertTrue(self.assess(999).reconciliation_required)

    def test_contradiction(self):
        self.observe()
        self.observe("later",1001,1)
        self.assertFalse(self.store.fresh_gross_flat(1001))
        self.assertTrue(self.assess(1001).reconciliation_required)

    def test_conflict(self):
        self.observe()
        self.assertEqual(self.observe(pending=1),"invalid_halted")
        self.assertTrue(self.assess(1000).reconciliation_required)

    def test_regression(self):
        self.observe(stamp=1001)
        self.observe("earlier",1000)
        self.assertTrue(self.assess(1001).reconciliation_required)

    def test_missing_halt(self):
        self.observe()
        (self.root/"halt.json").unlink()
        self.assertEqual(self.assess(1000).status,"invalid_halt_evidence")

    def test_closed_database(self):
        self.store.close()
        self.assertEqual(self.assess(1000).status,"ledger_unavailable_or_invalid")

    def test_net_only_and_hedged_denied(self):
        obs=FlatObservation("net",self.intent.intent_id,1000,0,0,True)
        self.store.reconcile_flat(obs,1000)
        self.assertTrue(self.store.confirmed_flat())
        self.assertTrue(self.assess(1000).reconciliation_required)
        self.store.reconcile_gross(GrossObservation(obs,1000,1000,True),1000)
        self.assertTrue(self.assess(1000).reconciliation_required)
