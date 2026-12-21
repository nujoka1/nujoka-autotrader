"""Receipt-bound execution/observation chronology regressions."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from autotrader.execution_events import ExecutionEvent
from autotrader.execution_intent import from_receipt
from autotrader.fixture_execution_store import FixtureStore
from autotrader.fixture_reconciliation import FlatObservation
from autotrader.gross_reconciliation import GrossObservation
from autotrader.risk_receipt import record_admission
from autotrader.supervisor_health import Clock
from autotrader.supervisor_interlock import persist_halt
from autotrader.supervisor_recovery import assess_recovery
from test_risk_integration import inputs, NOW


class ReconciliationChronologyTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)/"fixture.db"
        self.receipt = record_admission(NOW, **inputs())
        self.intent = from_receipt(self.receipt, side=1)
        persist_halt(self.path.parent, "startup")

    def assert_recovery(self, store, now_ms, required):
        assessment = assess_recovery(
            self.path.parent, store,
            Clock("12345678-1234-1234-1234-123456789abc", now_ms, now_ms))
        self.assertEqual(assessment.reconciliation_required, required)
        self.assertFalse(assessment.trading_authorized)
        self.assertFalse(assessment.flatten_authorized)

    def start(self, store):
        store.begin(self.intent, receipt=self.receipt)
        store.apply(ExecutionEvent("fill", self.intent.intent_id, "fill", 20),
                    available_ms=NOW+1)
        store.apply(ExecutionEvent("close", self.intent.intent_id, "close_fill", 20),
                    available_ms=NOW+10)

    def inventory(self, oid, observed_ms):
        return GrossObservation(FlatObservation(
            oid, self.intent.intent_id, observed_ms, 0, 0, True), 0, 0, True)

    def test_pre_execution_inventory_is_not_current(self):
        with FixtureStore(self.path) as store:
            self.start(store)
            g = self.inventory("old", NOW+5)
            store.reconcile_flat(g.observation, NOW+20)
            store.reconcile_gross(g, NOW+20)
            self.assertFalse(store.fresh_flat(NOW+20))
            self.assertFalse(store.fresh_gross_flat(NOW+20))
            self.assert_recovery(store, NOW+20, True)
        with FixtureStore(self.path, recover=True) as store:
            self.assertFalse(store.fresh_flat(NOW+20))
            self.assertFalse(store.fresh_gross_flat(NOW+20))
            self.assert_recovery(store, NOW+20, True)
            self.assertTrue(store.state().halted)

    def test_same_millisecond_is_ambiguous_then_new_evidence_qualifies(self):
        with FixtureStore(self.path) as store:
            self.start(store)
            equal = self.inventory("equal", NOW+10)
            store.reconcile_flat(equal.observation, NOW+11)
            store.reconcile_gross(equal, NOW+11)
            self.assertFalse(store.fresh_flat(NOW+11))
            self.assertFalse(store.fresh_gross_flat(NOW+11))
            current = self.inventory("current", NOW+12)
            store.reconcile_flat(current.observation, NOW+12)
            store.reconcile_gross(current, NOW+12)
            self.assertTrue(store.fresh_flat(NOW+12))
            self.assertTrue(store.fresh_gross_flat(NOW+12))
            self.assert_recovery(store, NOW+12, False)
            self.assertFalse(store.state().trading_authorized)
        with FixtureStore(self.path, recover=True) as store:
            self.assertTrue(store.fresh_gross_flat(NOW+12))
            self.assert_recovery(store, NOW+12, False)
            self.assertTrue(store.state().halted)

    def test_observation_not_yet_available_at_assessment_time(self):
        with FixtureStore(self.path) as store:
            self.start(store)
            current = self.inventory("current", NOW+11)
            store.reconcile_flat(current.observation, NOW+20)
            store.reconcile_gross(current, NOW+20)
            self.assertFalse(store.fresh_flat(NOW+19))
            self.assertFalse(store.fresh_gross_flat(NOW+19))
            self.assertTrue(store.fresh_flat(NOW+20))
            self.assertTrue(store.fresh_gross_flat(NOW+20))

    def test_wrong_intent_rejection_and_conflict_recover(self):
        with FixtureStore(self.path) as store:
            store.begin(self.intent, receipt=self.receipt)
            event = ExecutionEvent("entry", self.intent.intent_id, "fill", 20)
            self.assertEqual(store.apply(event, available_ms=NOW+1), "applied")
            wrong = ExecutionEvent("different", "b"*64, "close_fill", 20)
            self.assertEqual(store.apply(wrong, available_ms=NOW+2), "invalid_halted")
            conflict = replace(event, intent_id="b"*64)
            self.assertEqual(store.apply(conflict, available_ms=NOW+3), "conflict_halted")
        with FixtureStore(self.path, recover=True) as store:
            self.assertEqual(store.state().directional_units, 20)
            self.assertTrue(store.state().halted)
            self.assertEqual(store.db.execute(
                "SELECT reason FROM fixture_rejections ORDER BY seq").fetchall(),
                [("invalid_transition",), ("conflict",)])
            self.assertFalse(store.fresh_gross_flat(NOW+3))

    def test_corrupted_wrong_intent_outcome_remains_unrecoverable(self):
        with FixtureStore(self.path) as store:
            store.begin(self.intent, receipt=self.receipt)
            event = ExecutionEvent("mismatch", "b"*64, "close_fill", 20)
            self.assertEqual(store.apply(event, available_ms=NOW+1), "invalid_halted")
            store.db.execute("UPDATE fixture_availability SET outcome='applied'")
        with self.assertRaises(ValueError):
            FixtureStore(self.path, recover=True)


if __name__ == "__main__":
    unittest.main()
