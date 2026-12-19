import tempfile
import unittest
from pathlib import Path
from autotrader.execution_intent import ExecutionIntent
from autotrader.execution_events import ExecutionEvent
from autotrader.fixture_execution_store import FixtureStore
from autotrader.fixture_reconciliation import FlatObservation

class SignedExposureTests(unittest.TestCase):
    def test_reversal_replay_both_directions(self):
        for side in (-1,1):
            with self.subTest(side=side), tempfile.TemporaryDirectory() as root:
                path=Path(root)/"fixture.db"
                intent=ExecutionIntent("a"*64,"candidate","EURUSD",side,1000,100)
                def event(eid,kind,units=0):
                    return ExecutionEvent(eid,intent.intent_id,kind,units)
                with FixtureStore(path) as store:
                    store.begin(intent)
                    for e in (event("entry","fill",1000),event("close","close_request"),
                              event("reverse","close_fill",1300)):
                        self.assertEqual(store.apply(e),"applied")
                    self.assertEqual(store.apply(event("reverse","close_fill",1300)),"duplicate")
                    state=store.state()
                    self.assertEqual((state.open_units,state.directional_units,state.state,state.halted),
                                     (-300,-300*side,"unknown",True))
                    self.assertEqual((state.protected,state.stop_id),(0,None))
                    obs=FlatObservation("reverse-observation",intent.intent_id,1000,-300*side,0,True)
                    self.assertEqual(store.reconcile_flat(obs,1000),"external_exposure")
                    self.assertFalse(store.fresh_flat(1000))
                with FixtureStore(path,recover=True) as store:
                    self.assertEqual(store.state(),state)
                    self.assertFalse(store.confirmed_flat())
                    self.assertFalse(store.state().trading_authorized)
    def test_signed_observation_bounds(self):
        for value in (True,100_000_001,-100_000_001):
            with self.assertRaises(ValueError):
                FlatObservation("obs","a"*64,1000,value,0,True)

    def test_offset_reversal_does_not_establish_flatness(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            intent=ExecutionIntent("a"*64,"candidate","EURUSD",1,1000,100)
            with FixtureStore(path) as store:
                store.begin(intent)
                for eid,kind,units in (("entry","fill",600),("close","close_request",0),
                                       ("reverse","close_fill",900),("offset","fill",300)):
                    self.assertEqual(store.apply(ExecutionEvent(eid,intent.intent_id,kind,units)),"applied")
                state=store.state()
                self.assertEqual((state.open_units,state.state,state.halted),(0,"unknown",True))
                self.assertFalse(store.fresh_flat(1000))
                obs=FlatObservation("pending",intent.intent_id,1000,0,1,True)
                self.assertEqual(store.reconcile_flat(obs,1000),"external_exposure")
                self.assertFalse(store.confirmed_flat())
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(store.state(),state)
                self.assertFalse(store.fresh_flat(1000))
