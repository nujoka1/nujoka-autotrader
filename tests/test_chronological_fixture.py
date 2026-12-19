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

    def test_receipt_corruption_and_deletion(self):
        for sql in ("DELETE FROM fixture_receipt",
                    "UPDATE fixture_receipt SET payload=X'00'",
                    "UPDATE fixture_receipt SET sha256='invalid'"):
            with self.subTest(sql=sql), tempfile.TemporaryDirectory() as root:
                path=Path(root)/"fixture.db"
                with FixtureStore(path) as store:
                    start_fixture(store,NOW,side=1,**inputs())
                    store.db.execute(sql)
                with self.assertRaises(ValueError):
                    FixtureStore(path,recover=True)
    def test_receipt_transaction_rollback(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                store.db.execute("CREATE TRIGGER fail_intent BEFORE UPDATE OF state ON fixture_execution_v1 BEGIN SELECT RAISE(ABORT,'injected'); END")
                with self.assertRaises(sqlite3.IntegrityError):
                    start_fixture(store,NOW,side=1,**inputs())
                self.assertIsNone(store.state())
                self.assertEqual(store.db.execute("SELECT count(*) FROM fixture_receipt").fetchone()[0],0)
