import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from test_risk_integration import inputs,NOW
from autotrader.chronological_fixture import start_fixture
from autotrader.fixture_execution_store import FixtureStore
from autotrader.risk_receipt import record_admission

class ChronologicalFixtureTests(unittest.TestCase):
    def test_admitted_restart(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            args=inputs()
            with FixtureStore(path) as store:
                result=start_fixture(store,NOW,side=1,**args)
                self.assertIsNotNone(result.intent)
                self.assertEqual(result.receipt_sha256,record_admission(NOW,**args).sha256)
                self.assertEqual(store.state().intent,result.intent)
                self.assertFalse(result.trading_authorized)
                self.assertFalse(result.flatten_authorized)
                with self.assertRaises(ValueError):
                    start_fixture(store,NOW,side=1,**args)
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(store.state().intent,result.intent)
                self.assertTrue(store.state().halted)
    def test_denied_no_intent(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            args=inputs()
            args["snapshot"]=replace(args["snapshot"],halted=True)
            with FixtureStore(path) as store:
                result=start_fixture(store,NOW,side=1,**args)
                self.assertIsNone(result.intent)
                self.assertIsNone(store.state())
                self.assertFalse(result.trading_authorized)
                self.assertFalse(result.flatten_authorized)
            with FixtureStore(path,recover=True) as store:
                self.assertIsNone(store.state())
