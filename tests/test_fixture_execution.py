import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from autotrader.execution_intent import ExecutionIntent
from autotrader.execution_events import ExecutionEvent, Exposure, reduce_event
from autotrader.fixture_execution_store import FixtureStore
from autotrader.fixture_reconciliation import FlatObservation
from autotrader.execution_ledger import Ledger


class FixtureExecutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"fixture.db"
        self.intent=ExecutionIntent("a"*64,"candidate","EURUSD",1,1000,200)

    def event(self,eid,kind,units=0,**kwargs):
        return ExecutionEvent(eid,self.intent.intent_id,kind,units,**kwargs)

    def observation(self,eid="obs",**kwargs):
        fields=dict(observation_id=eid,intent_id=self.intent.intent_id,
                    observed_ms=1000,open_units=0,pending_orders=0,complete=True)
        fields.update(kwargs)
        return FlatObservation(**fields)

    def test_identity(self):
        self.assertEqual(self.intent.intent_id,ExecutionIntent("a"*64,"candidate","EURUSD",1,1000,200).intent_id)
        self.assertFalse(self.intent.trading_authorized)
        with self.assertRaises(ValueError):
            ExecutionIntent("a"*64,"candidate","EURUSD",1,0,200)

    def test_partial_protection_and_close(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            self.assertEqual(s.apply(self.event("a","fill",400)),"applied")
            self.assertEqual(s.apply(self.event("b","protect",400,stop_id="stop",stop_distance_points=200)),"applied")
            self.assertEqual(s.state().state,"protected")
            self.assertEqual(s.apply(self.event("c","fill",600)),"applied")
            self.assertEqual(s.state().state,"open_unprotected")
            self.assertEqual(s.apply(self.event("d","close_request")),"applied")
            self.assertEqual(s.apply(self.event("e","close_fill",1000)),"applied")
            self.assertFalse(s.confirmed_flat())
            self.assertEqual(s.reconcile_flat(self.observation(),1000),"synthetic_flat_consistent")
            self.assertTrue(s.confirmed_flat())
            self.assertTrue(s.state().halted)
        with FixtureStore(self.path,recover=True) as s:
            self.assertTrue(s.confirmed_flat())
            self.assertTrue(s.state().halted)

    def test_duplicate_and_conflict(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            e=self.event("a","fill",400)
            self.assertEqual(s.apply(e),"applied")
            self.assertEqual(s.apply(e),"duplicate")
            self.assertEqual(s.apply(self.event("a","fill",500)),"conflict_halted")
            self.assertEqual(s.state().filled,400)
            self.assertTrue(s.state().halted)
            self.assertEqual(s.db.execute("SELECT count(*) FROM fixture_rejections").fetchone()[0],1)

    def test_invalid_transitions(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            self.assertEqual(s.apply(self.event("a","close_request")),"invalid_halted")
            self.assertEqual(s.state().filled,0)
            self.assertTrue(s.state().halted)
            self.assertEqual(s.apply(self.event("b","fill",400)),"applied")
            self.assertEqual(s.apply(self.event("c","protect",400,stop_id="s",stop_distance_points=201)),"invalid_halted")
            self.assertEqual(s.apply(self.event("d","protect",399,stop_id="s",stop_distance_points=200)),"invalid_halted")
            self.assertEqual(s.state().state,"open_unprotected")

    def test_overfill_persisted_and_replayed(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            event=self.event("overfill","fill",1001)
            self.assertEqual(s.apply(event),"applied")
            self.assertEqual(s.apply(event),"duplicate")
            self.assertEqual((s.state().open_units,s.state().state,s.state().halted),
                             (1001,"unknown",True))
            self.assertEqual(s.reconcile_flat(self.observation(),1000),"local_exposure_unresolved")
            self.assertFalse(s.fresh_flat(1000))
            self.assertFalse(s.state().trading_authorized)
        with FixtureStore(self.path,recover=True) as s:
            self.assertEqual((s.state().open_units,s.state().state,s.state().halted),
                             (1001,"unknown",True))
            self.assertFalse(s.confirmed_flat())
            self.assertFalse(s.fresh_flat(1000))

    def test_reconciliation_rejections(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            s.apply(self.event("a","unknown"))
            self.assertEqual(s.reconcile_flat(self.observation("a"),3001),"stale_or_future")
            self.assertEqual(s.reconcile_flat(self.observation("b",pending_orders=1),1000),"external_exposure")
            self.assertEqual(s.reconcile_flat(self.observation("c",complete=False),1000),"incomplete")
            self.assertFalse(s.confirmed_flat())

    def test_rollback(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            s.db.execute("CREATE TRIGGER fail_update BEFORE UPDATE OF state ON fixture_execution_v1 BEGIN SELECT RAISE(ABORT,'injected'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                s.apply(self.event("a","fill",400))
            self.assertEqual(s.state().filled,0)
            self.assertEqual(s.db.execute("SELECT count(*) FROM fixture_events").fetchone()[0],0)

    def test_ownership_and_legacy(self):
        with FixtureStore(self.path):
            with self.assertRaises(BlockingIOError):
                FixtureStore(self.path,recover=True)
            with self.assertRaises(ValueError):
                Ledger(self.path)
        with FixtureStore(self.path,recover=True):
            pass

    def test_corrupted_reconciliation(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            s.apply(self.event("a","unknown"))
            s.reconcile_flat(self.observation(),1000)
            s.db.execute("UPDATE fixture_reconciliation SET outcome='invalid'")
        with self.assertRaises(ValueError):
            FixtureStore(self.path,recover=True)

    def test_corrupted_exposure(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            s.apply(self.event("a","fill",400))
            data=json.loads(s.db.execute("SELECT state FROM fixture_execution_v1").fetchone()[0])
            data["filled"]=500
            s.db.execute("UPDATE fixture_execution_v1 SET state=?",(json.dumps(data),))
        with self.assertRaises(ValueError):
            FixtureStore(self.path,recover=True)

    def test_schema_version(self):
        with FixtureStore(self.path) as s:
            s.db.execute("PRAGMA user_version=2")
        with self.assertRaises(ValueError):
            FixtureStore(self.path,recover=True)

    def test_corrupted_event(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            s.apply(self.event("a","fill",400))
            s.db.execute("UPDATE fixture_events SET event_id='different'")
        with self.assertRaises(ValueError):
            FixtureStore(self.path,recover=True)

    def test_reconciliation_conflict(self):
        with FixtureStore(self.path) as s:
            s.begin(self.intent)
            s.apply(self.event("a","unknown"))
            obs=self.observation()
            self.assertEqual(s.reconcile_flat(obs,1000),"synthetic_flat_consistent")
            self.assertEqual(s.reconcile_flat(obs,1000),"duplicate")
            self.assertEqual(s.reconcile_flat(self.observation(pending_orders=1),1000),"conflict_halted")
            self.assertTrue(s.state().halted)

    def test_pre_intent_observation(self):
        with FixtureStore(self.path) as s:
            self.assertEqual(s.reconcile_flat(self.observation(),1000),"missing_intent")
            with self.assertRaises(ValueError):
                s.begin(self.intent)
        with FixtureStore(self.path,recover=True) as s:
            self.assertIsNone(s.state())

    def test_cross_process_ownership(self):
        import subprocess
        import sys
        code="from autotrader.fixture_execution_store import FixtureStore; import sys; FixtureStore(sys.argv[1],recover=True)"
        with FixtureStore(self.path):
            result=subprocess.run([sys.executable,"-c",code,str(self.path)],
                                  capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertIn("BlockingIOError",result.stderr)
        result=subprocess.run([sys.executable,"-c",code,str(self.path)],
                              capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_risk_receipt_integration(self):
        from dataclasses import replace
        from test_risk_integration import inputs,NOW
        from autotrader.risk_receipt import record_admission
        from autotrader.execution_intent import from_receipt
        receipt=record_admission(NOW,**inputs())
        intent=from_receipt(receipt,side=1)
        self.assertEqual(intent.receipt_sha256,receipt.sha256)
        self.assertEqual(intent.candidate_id,"a")
        self.assertEqual(intent.stop_points,100)
        self.assertFalse(intent.trading_authorized)
        self.assertNotEqual(intent.intent_id,from_receipt(receipt,side=-1).intent_id)
        with self.assertRaises(ValueError):
            from_receipt(replace(receipt,payload=receipt.payload+b" "),side=1)
        args=inputs()
        args["snapshot"]=replace(args["snapshot"],halted=True)
        with self.assertRaises(ValueError):
            from_receipt(record_admission(NOW,**args),side=1)

    def test_forced_termination_recovery(self):
        import subprocess
        import sys
        import select
        code=("from autotrader.fixture_execution_store import FixtureStore; "
              "from autotrader.execution_intent import ExecutionIntent; "
              "from autotrader.execution_events import ExecutionEvent; "
              "import sys,time; s=FixtureStore(sys.argv[1]); "
              "i=ExecutionIntent('a'*64,'candidate','EURUSD',1,1000,200); "
              "s.begin(i); s.apply(ExecutionEvent('fill',i.intent_id,'fill',400)); "
              "print('ready',flush=True); time.sleep(60)")
        p=subprocess.Popen([sys.executable,"-c",code,str(self.path)],
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            self.assertTrue(select.select([p.stdout],[],[],10)[0],"child readiness timeout")
            self.assertEqual(p.stdout.readline().strip(),"ready")
        finally:
            p.kill()
            p.communicate(timeout=10)
        with FixtureStore(self.path,recover=True) as s:
            self.assertEqual(s.state().filled,400)
            self.assertTrue(s.state().halted)
            self.assertFalse(s.confirmed_flat())
