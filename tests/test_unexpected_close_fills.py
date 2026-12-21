"""Regression: account for execution facts even when locally unexpected."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from autotrader.execution_events import ExecutionEvent, Exposure, reduce_event
from autotrader.execution_intent import ExecutionIntent
from autotrader.fixture_execution_store import FixtureStore
from autotrader.fixture_reconciliation import FlatObservation
from autotrader.gross_reconciliation import GrossObservation


class UnexpectedCloseFillTests(unittest.TestCase):
    def intent(self, side=1):
        return ExecutionIntent("a"*64, "candidate", "EURUSD", side, 1000, 100)

    def test_unexpected_closes_across_lifecycle(self):
        for side in (-1, 1):
            intent = self.intent(side)
            states = [
                Exposure(intent),
                Exposure(intent, state="rejected"),
                Exposure(intent, filled=400, state="open_unprotected", halted=True),
                Exposure(intent, filled=400, protected=400, state="protected",
                         halted=True, stop_id="stop"),
                Exposure(intent, filled=400, closed=400, state="closed", halted=True),
                Exposure(intent, filled=400, state="unknown", halted=True),
            ]
            for state in states:
                with self.subTest(side=side, state=state.state):
                    event = ExecutionEvent("unexpected", intent.intent_id, "close_fill", 100)
                    result = reduce_event(state, event)
                    self.assertEqual(result.closed, state.closed+100)
                    self.assertEqual(result.directional_units, side*(state.open_units-100))
                    self.assertEqual((result.state, result.halted), ("unknown", True))
                    self.assertEqual((result.protected, result.stop_id), (0, None))
                    self.assertFalse(result.trading_authorized)

    def test_overclose_persisted_and_denies_flatness(self):
        for side in (-1, 1):
            with self.subTest(side=side), TemporaryDirectory() as folder:
                path = Path(folder)/"fixture.db"
                intent = self.intent(side)
                close = ExecutionEvent("close", intent.intent_id, "close_fill", 200)
                with FixtureStore(path) as store:
                    store.begin(intent)
                    self.assertEqual(store.apply(close), "applied")
                    self.assertEqual(store.apply(close), "duplicate")
                    self.assertEqual(store.state().directional_units, -side*200)
                    obs = FlatObservation("flat", intent.intent_id, 1000, 0, 0, True)
                    inventory = GrossObservation(obs, 0, 0, True)
                    self.assertEqual(store.reconcile_gross(inventory, 1000),
                                     "local_exposure_unresolved")
                    self.assertFalse(store.fresh_gross_flat(1000))
                with FixtureStore(path, recover=True) as store:
                    self.assertEqual(store.state().directional_units, -side*200)
                    self.assertEqual(store.state().closed, 200)
                    self.assertTrue(store.state().halted)
                    self.assertFalse(store.fresh_gross_flat(1000))

    def test_receipt_bound_reverse_exposure_replays(self):
        from test_risk_integration import inputs, NOW
        from autotrader.risk_receipt import record_admission
        from autotrader.execution_intent import from_receipt

        receipt = record_admission(NOW, **inputs())
        for side in (-1, 1):
            with self.subTest(side=side), TemporaryDirectory() as folder:
                path = Path(folder)/"fixture.db"
                intent = from_receipt(receipt, side=side)
                event = ExecutionEvent("unexpected", intent.intent_id, "close_fill", 20)
                with FixtureStore(path) as store:
                    store.begin(intent, receipt=receipt)
                    self.assertEqual(store.apply(event, available_ms=NOW), "applied")
                    self.assertEqual(store.apply(event, available_ms=NOW), "duplicate")
                    obs = FlatObservation("reverse", intent.intent_id, NOW+1,
                                          -side*20, 0, True)
                    inventory = GrossObservation(obs, max(0, -side*20),
                                                 max(0, side*20), True)
                    self.assertEqual(store.reconcile_gross(inventory, NOW+1),
                                     "external_exposure")
                with FixtureStore(path, recover=True) as store:
                    self.assertEqual(store.state().directional_units, -side*20)
                    self.assertTrue(store.state().halted)
                    self.assertFalse(store.fresh_gross_flat(NOW+1))

    def test_old_fixture_version_refuses_reinterpretation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"fixture.db"
            with FixtureStore(path) as store:
                store.begin(self.intent())
                store.db.execute("PRAGMA user_version=9")
            with self.assertRaisesRegex(ValueError, "unsupported fixture schema version"):
                FixtureStore(path, recover=True)

    def test_matching_close_flow_retains_partial_closing_state(self):
        intent = self.intent()
        state = Exposure(intent, filled=400, state="closing", halted=True)
        state = reduce_event(state, ExecutionEvent("partial", intent.intent_id,
                                                   "close_fill", 100))
        self.assertEqual((state.open_units, state.state), (300, "closing"))
        state = reduce_event(state, ExecutionEvent("over", intent.intent_id,
                                                   "close_fill", 500))
        self.assertEqual((state.open_units, state.state, state.halted),
                         (-200, "unknown", True))

    def test_wrong_intent_is_not_accounted(self):
        intent = self.intent()
        with self.assertRaises(ValueError):
            reduce_event(Exposure(intent), ExecutionEvent("wrong", "b"*64, "close_fill", 100))

if __name__ == "__main__":
    unittest.main()
