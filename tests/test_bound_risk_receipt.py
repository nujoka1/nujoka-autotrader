import tempfile
import unittest
import json
from pathlib import Path
from dataclasses import replace
from test_risk_integration import inputs, NOW
from autotrader.bound_strategy_decision import BoundStrategyDecision
from autotrader.bound_risk_receipt import issue_bound_receipt, bound_intent, quote_fingerprint
from autotrader.chronological_fixture import start_bound_fixture
from autotrader.fixture_execution_store import FixtureStore
from autotrader.risk_receipt import record_admission


class BoundReceiptTests(unittest.TestCase):
    def setUp(self):
        self.args = inputs()
        contract = self.args["contract"]
        self.decision = BoundStrategyDecision(
            "momentum", contract.candidate_id, 1, NOW,
            quote_fingerprint(self.args["quote"]), contract.stop_points)

    def issue(self):
        return issue_bound_receipt(NOW, decision=self.decision, **self.args)

    def test_both_directions_restart(self):
        for side in (-1, 1):
            with self.subTest(side=side), tempfile.TemporaryDirectory() as root:
                path = Path(root) / "fixture.db"
                with FixtureStore(path) as store:
                    result = start_bound_fixture(store, NOW,
                        decision=replace(self.decision, side=side), **self.args)
                    self.assertEqual(result.intent.side, side)
                    self.assertFalse(result.trading_authorized)
                with FixtureStore(path, recover=True) as store:
                    self.assertEqual(store.state().intent, result.intent)
                    self.assertTrue(store.state().halted)

    def test_substitution_and_staleness(self):
        receipt = self.issue()
        for decision in (replace(self.decision, side=-1),
                         replace(self.decision, candidate_id="other"),
                         replace(self.decision, stop_points=self.decision.stop_points+1)):
            with self.assertRaises(ValueError):
                bound_intent(receipt, expected_decision=decision, asof_ms=NOW)
        with self.assertRaises(ValueError):
            bound_intent(receipt, expected_decision=self.decision, asof_ms=NOW+2001)

    def test_legacy_and_corrupt_receipts(self):
        for receipt in (record_admission(NOW, **self.args),
                        replace(self.issue(), sha256="0"*64)):
            with self.assertRaises(ValueError):
                bound_intent(receipt, expected_decision=self.decision, asof_ms=NOW)

    def test_store_rejects_modified_intent(self):
        receipt = self.issue()
        intent = bound_intent(receipt, expected_decision=self.decision, asof_ms=NOW)
        with tempfile.TemporaryDirectory() as root:
            with FixtureStore(Path(root)/"fixture.db") as store:
                for changed in (replace(intent, side=-intent.side),
                                replace(intent, units=1 if intent.units != 1 else 2)):
                    with self.assertRaises(ValueError):
                        store.begin(changed, receipt=receipt)
                    self.assertIsNone(store.state())

    def test_recovery_rejects_reversed_state(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                start_bound_fixture(store, NOW, decision=self.decision, **self.args)
                raw = store.db.execute("SELECT state FROM fixture_execution_v1").fetchone()[0]
                state = json.loads(raw)
                state["intent"]["side"] *= -1
                store.db.execute("UPDATE fixture_execution_v1 SET state=?", (json.dumps(state),))
            with self.assertRaises(ValueError):
                FixtureStore(path, recover=True)
