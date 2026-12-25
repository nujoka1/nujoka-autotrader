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
                with FixtureStore(path, require_bound_receipt=True) as store:
                    result = start_bound_fixture(store, NOW,
                        decision=replace(self.decision, side=side), **self.args)
                    self.assertEqual(result.intent.side, side)
                    self.assertFalse(result.trading_authorized)
                with FixtureStore(path, recover=True, require_bound_receipt=True) as store:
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
            with FixtureStore(path, require_bound_receipt=True) as store:
                start_bound_fixture(store, NOW, decision=self.decision, **self.args)
                raw = store.db.execute("SELECT state FROM fixture_execution_v1").fetchone()[0]
                state = json.loads(raw)
                state["intent"]["side"] *= -1
                store.db.execute("UPDATE fixture_execution_v1 SET state=?", (json.dumps(state),))
            with self.assertRaises(ValueError):
                FixtureStore(path, recover=True, require_bound_receipt=True)

    def test_freshness_exact_boundaries(self):
        receipt = self.issue()
        for offset in (0, 1999, 2000):
            with self.subTest(offset=offset):
                intent = bound_intent(receipt, expected_decision=self.decision,
                                      asof_ms=NOW + offset)
                self.assertEqual(intent.side, self.decision.side)
        for offset in (-1, 2001):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                bound_intent(receipt, expected_decision=self.decision,
                             asof_ms=NOW + offset)

    def test_issuance_rejects_future_and_expired_decisions(self):
        for offset in (-2001, 1):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                issue_bound_receipt(
                    NOW, decision=replace(self.decision, decision_ms=NOW + offset),
                    **self.args)

    def test_issuance_rejects_context_substitution(self):
        for decision in (
            replace(self.decision, quote_sha256="0" * 64),
            replace(self.decision, candidate_id="other"),
            replace(self.decision, stop_points=self.decision.stop_points + 1),
        ):
            with self.subTest(decision=decision), self.assertRaises(ValueError):
                issue_bound_receipt(NOW, decision=decision, **self.args)

    def test_malformed_and_oversized_receipts_with_valid_digest(self):
        from hashlib import sha256
        for payload in (b"{", b"null", b"{}", b" " * (8 * 1024 * 1024 + 1)):
            with self.subTest(length=len(payload)), self.assertRaises(ValueError):
                receipt = replace(self.issue(), payload=payload,
                                  sha256=sha256(payload).hexdigest())
                bound_intent(receipt, expected_decision=self.decision, asof_ms=NOW)

    def test_rehashed_outer_context_tampering(self):
        from hashlib import sha256
        from autotrader.risk_receipt import _encode
        receipt = self.issue()
        for field, value in (
            ("protocol", "risk_admission_fixture_v2"),
            ("decision_sha256", "0" * 64),
            ("admission", {}),
            ("legacy_sha256", "0" * 64),
        ):
            with self.subTest(field=field):
                data = json.loads(receipt.payload)
                data[field] = value
                payload = _encode(data)
                changed = replace(receipt, payload=payload,
                                  sha256=sha256(payload).hexdigest())
                self.assertTrue(changed.verify_integrity())
                with self.assertRaises(ValueError):
                    bound_intent(changed, expected_decision=self.decision, asof_ms=NOW)

    def test_rehashed_inner_quote_substitution(self):
        from hashlib import sha256
        from autotrader.risk_receipt import _encode
        receipt = self.issue()
        data = json.loads(receipt.payload)
        inner = json.loads(data["legacy_payload"])
        inner["quote"] = {}
        legacy = _encode(inner)
        data["legacy_payload"] = legacy.decode("utf-8")
        data["legacy_sha256"] = sha256(legacy).hexdigest()
        payload = _encode(data)
        changed = replace(receipt, payload=payload,
                          sha256=sha256(payload).hexdigest())
        with self.assertRaises(ValueError):
            bound_intent(changed, expected_decision=self.decision, asof_ms=NOW)

    def test_recovery_is_not_trading_authority(self):
        from autotrader.bound_risk_receipt import recover_bound_intent
        receipt = self.issue()
        recovered = recover_bound_intent(receipt)
        self.assertEqual(recovered, bound_intent(
            receipt, expected_decision=self.decision, asof_ms=NOW))
        self.assertFalse(recovered.trading_authorized)
        self.assertFalse(receipt.trading_authorized)
        with self.assertRaises(ValueError):
            bound_intent(receipt, expected_decision=self.decision, asof_ms=NOW + 2001)

    def test_bound_store_rejects_missing_and_legacy_receipts(self):
        from autotrader.execution_intent import from_receipt
        receipt = self.issue()
        intent = bound_intent(receipt, expected_decision=self.decision, asof_ms=NOW)
        legacy = record_admission(NOW, **self.args)
        legacy_intent = from_receipt(legacy, side=-1)
        with tempfile.TemporaryDirectory() as root:
            with FixtureStore(Path(root)/"fixture.db", require_bound_receipt=True) as store:
                for candidate, evidence in ((intent, None), (legacy_intent, legacy)):
                    with self.assertRaisesRegex(ValueError, "bound receipt required"):
                        store.begin(candidate, receipt=evidence)
                    self.assertIsNone(store.state())
                    self.assertEqual(store.db.execute("SELECT COUNT(*) FROM fixture_receipt").fetchone()[0], 0)
                store.begin(intent, receipt=receipt)
                self.assertEqual(store.state().intent, intent)

    def test_bound_recovery_rejects_removed_receipt(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"fixture.db"
            with FixtureStore(path, require_bound_receipt=True) as store:
                start_bound_fixture(store, NOW, decision=self.decision, **self.args)
                with store.transaction():
                    store.db.execute("DELETE FROM fixture_receipt")
                    store.db.execute("UPDATE fixture_execution_v1 SET receipt_required=0")
            with self.assertRaisesRegex(ValueError, "bound receipt required"):
                FixtureStore(path, recover=True, require_bound_receipt=True)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT halted FROM fixture_execution_v1").fetchone(), (1,))

    def test_bound_recovery_rejects_valid_legacy_store(self):
        import sqlite3
        from autotrader.execution_intent import from_receipt
        legacy = record_admission(NOW, **self.args)
        intent = from_receipt(legacy, side=-1)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                store.begin(intent, receipt=legacy)
            with self.assertRaisesRegex(ValueError, "bound receipt required"):
                FixtureStore(path, recover=True, require_bound_receipt=True)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT halted FROM fixture_execution_v1").fetchone(), (1,))
            with FixtureStore(path, recover=True) as store:
                self.assertEqual(store.state().intent, intent)
                self.assertTrue(store.state().halted)

    def test_bound_begin_rolls_back_receipt_on_state_write_failure(self):
        import sqlite3
        receipt = self.issue()
        intent = bound_intent(receipt, expected_decision=self.decision, asof_ms=NOW)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"fixture.db"
            with FixtureStore(path, require_bound_receipt=True) as store:
                store.db.execute(
                    "CREATE TEMP TRIGGER reject_state BEFORE UPDATE OF state "
                    "ON fixture_execution_v1 BEGIN "
                    "SELECT RAISE(ABORT, 'injected state write failure'); END")
                with self.assertRaisesRegex(sqlite3.IntegrityError, "injected state write failure"):
                    store.begin(intent, receipt=receipt)
                self.assertFalse(store.db.in_transaction)
                self.assertIsNone(store.state())
                self.assertEqual(store.db.execute("SELECT COUNT(*) FROM fixture_receipt").fetchone(), (0,))
                self.assertEqual(store.db.execute("SELECT receipt_required FROM fixture_execution_v1").fetchone(), (0,))
            with FixtureStore(path, recover=True, require_bound_receipt=True) as store:
                self.assertIsNone(store.state())
                self.assertEqual(store.db.execute("SELECT halted FROM fixture_execution_v1").fetchone(), (1,))
                with self.assertRaises(ValueError):
                    store.begin(intent, receipt=receipt)

    def test_bound_recovery_rejects_incomplete_initialization(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"fixture.db"
            path.touch()
            with self.assertRaisesRegex(ValueError, "unsupported fixture schema version"):
                FixtureStore(path, recover=True, require_bound_receipt=True)
            with self.assertRaisesRegex(ValueError, "unsupported fixture schema version"):
                FixtureStore(path, recover=True, require_bound_receipt=True)

    def test_bound_admission_requires_bound_only_store(self):
        with tempfile.TemporaryDirectory() as root:
            with FixtureStore(Path(root)/"fixture.db") as store:
                with self.assertRaisesRegex(ValueError, "bound receipt store required"):
                    start_bound_fixture(store, NOW, decision=self.decision, **self.args)
                self.assertIsNone(store.state())
                self.assertEqual(store.db.execute("SELECT COUNT(*) FROM fixture_receipt").fetchone(), (0,))

    def test_bound_policy_survives_default_recovery(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"fixture.db"
            with FixtureStore(path, require_bound_receipt=True) as store:
                result = start_bound_fixture(store, NOW, decision=self.decision, **self.args)
                self.assertEqual(store.db.execute("PRAGMA user_version").fetchone(), (11,))
            with FixtureStore(path, recover=True) as store:
                self.assertTrue(store.requires_bound_receipt)
                self.assertEqual(store.state().intent, result.intent)
                self.assertTrue(store.state().halted)

    def test_default_recovery_cannot_bypass_bound_policy(self):
        import sqlite3
        from autotrader.execution_intent import from_receipt
        from autotrader.fixture_execution_store import encode
        from autotrader.execution_events import Exposure
        legacy = record_admission(NOW, **self.args)
        intent = from_receipt(legacy, side=-1)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"fixture.db"
            with FixtureStore(path, require_bound_receipt=True) as store:
                start_bound_fixture(store, NOW, decision=self.decision, **self.args)
                with store.transaction():
                    store.db.execute("UPDATE fixture_receipt SET payload=?,sha256=?", (legacy.payload, legacy.sha256))
                    store.db.execute("UPDATE fixture_execution_v1 SET state=?", (encode(Exposure(intent)),))
            with self.assertRaisesRegex(ValueError, "bound receipt required"):
                FixtureStore(path, recover=True, require_bound_receipt=False)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT halted FROM fixture_execution_v1").fetchone(), (1,))
