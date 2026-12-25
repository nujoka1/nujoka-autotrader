import unittest
from dataclasses import replace

from autotrader.bound_strategy_decision import BoundStrategyDecision


class BoundStrategyDecisionTests(unittest.TestCase):
    def setUp(self):
        self.decision = BoundStrategyDecision(
            "momentum", "candidate", 1, 1700000000000, "a" * 64, 100
        )

    def test_direction_changes_identity(self):
        short = replace(self.decision, side=-1)
        self.assertNotEqual(short.sha256, self.decision.sha256)
        self.assertFalse(short.trading_authorized)

    def test_stable_identity(self):
        self.assertEqual(replace(self.decision).sha256, self.decision.sha256)
        self.assertFalse(self.decision.trading_authorized)

    def test_each_field_bound(self):
        for field, value in (
            ("strategy_id", "other"), ("candidate_id", "other"),
            ("decision_ms", 1700000000001), ("quote_sha256", "b" * 64),
            ("stop_points", 101),
        ):
            with self.subTest(field=field):
                self.assertNotEqual(
                    replace(self.decision, **{field: value}).sha256,
                    self.decision.sha256,
                )

    def test_invalid_fields(self):
        for field, value in (
            ("side", True), ("side", 0), ("side", 2),
            ("decision_ms", -1), ("decision_ms", True),
            ("decision_ms", 2**63), ("quote_sha256", "x" * 64),
            ("quote_sha256", "a"), ("stop_points", 0),
            ("stop_points", True), ("stop_points", 100001),
            ("candidate_id", None), ("strategy_id", None),
        ):
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    replace(self.decision, **{field: value})
