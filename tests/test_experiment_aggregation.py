import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from autotrader.experiment_aggregation import aggregate, _pooled
from autotrader.experiment_registry import NAME, register, sha256
from autotrader.experiments import summary
from test_experiment_registry import report


class AggregationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.index = self.root / "scheduler-index.json"
        self.receipts = {}
        self.first = date(2016, 12, 1)
        self.end = date(2017, 2, 1)

    def publish(self, month, end, points, *, implementation="e" * 64, opened=False, mutate=None):
        value = report(month, end)
        epoch = (date.fromisoformat(month + "-01") - date(1970, 1, 1)).days * 86400000
        for item in value["reports"].values():
            costs = item["costs"]["commission_points"]
            trades = [
                {"entry_ms": epoch + 100*i, "exit_ms": epoch + 100*i + 10,
                 "side": 1, "entry": 100000, "exit": 100000 + net + costs,
                 "gross_points": net + costs, "net_points": net, "reason": "target"}
                for i, net in enumerate(points)
            ]
            item["result"] = {"trades": trades, "realized_points": sum(points),
                              "marked_points": sum(points) - (8 if opened else 0),
                              "max_marked_drawdown_points": 90,
                              "open_position": opened}
        if mutate:
            mutate(value)
        value["summary"] = {k: summary(v) for k, v in value["reports"].items()}
        path = self.root / (month + ".json")
        path.write_text(json.dumps(value))
        checksum = sha256(path.read_bytes())
        register(path, month, implementation, checksum)
        self.receipts[month] = checksum
        self.index.write_text(json.dumps({"config": {"fingerprint": "e" * 64},
                                          "reports": self.receipts}))
        return path

    def two(self):
        self.publish("2016-12", "2016-12-31", [20, -10, 0], opened=True)
        return self.publish("2017-01", "2017-01-31", [-40, 5])

    def test_weighted_totals_drawdowns_and_read_only(self):
        self.two()
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result = aggregate(self.root, self.first, self.end)
        self.assertEqual(result["months"], 2)
        self.assertFalse(result["continuous_replay"])
        self.assertFalse(result["research_accepted"])
        self.assertEqual(len(result["candidates"]), 5)
        for item in result["candidates"].values():
            self.assertEqual(item["trades"], 5)
            self.assertEqual(item["realized_points"], -25)
            self.assertEqual(item["profit_factor"], 0.5)
            self.assertEqual(item["win_rate"], 0.4)
            self.assertEqual(item["expectancy_points"], -5)
            self.assertEqual(item["stitched_closed_trade_drawdown_points"], 50)
            self.assertEqual(item["max_monthly_marked_drawdown_points"], 90)
            self.assertEqual(item["months_with_open_positions"], 1)
            self.assertEqual(item["monthly"][0]["marked_points"], 2)
            self.assertEqual(item["extra_cost_fixed_trades"]["2"], -35)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_gap_rejected(self):
        self.publish("2016-12", "2016-12-31", [])
        with self.assertRaisesRegex(ValueError, "missing scheduler receipt"):
            aggregate(self.root, self.first, self.end)

    def test_mixed_implementation_rejected(self):
        self.publish("2016-12", "2016-12-31", [])
        self.publish("2017-01", "2017-01-31", [], implementation="f" * 64)
        with self.assertRaisesRegex(ValueError, "registry mismatch"):
            aggregate(self.root, self.first, self.end)

    def test_tampered_report_rejected(self):
        path = self.two()
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "checksum"):
            aggregate(self.root, self.first, self.end)

    def test_partial_registry_rejected(self):
        self.two()
        with sqlite3.connect(self.root / NAME) as conn:
            conn.execute("DELETE FROM runs WHERE month='2017-01' AND candidate='EXP-001'")
        with self.assertRaisesRegex(ValueError, "registry mismatch"):
            aggregate(self.root, self.first, self.end)

    def test_registered_invalid_trade_rejected(self):
        def mutate(value):
            value["reports"]["EXP-001"]["result"]["trades"][0]["gross_points"] += 1
        self.publish("2016-12", "2016-12-31", [1], mutate=mutate)
        with self.assertRaisesRegex(ValueError, "arithmetic"):
            aggregate(self.root, self.first, date(2017, 1, 1))

    def test_no_trades_and_loss_streak(self):
        def row(points):
            return points, {"realized_points": sum(points), "open_position": False,
                            "monthly_marked_drawdown_points": 0}
        result = _pooled([row([-1]), row([-2]), row([]), row([-3])])
        self.assertEqual(result["longest_losing_month_streak"], 2)
        self.assertEqual(result["flat_months"], 1)
        empty = _pooled([row([])])
        self.assertIsNone(empty["profit_factor"])
        self.assertIsNone(empty["expectancy_points"])
        self.assertIsNone(empty["win_rate"])

    def test_range_rejected(self):
        for first, end in [(date(2016, 12, 2), self.end),
                           (self.first, date(2025, 2, 1)), (self.end, self.first)]:
            with self.subTest(first=first, end=end), self.assertRaises(ValueError):
                aggregate(self.root, first, end)


if __name__ == "__main__":
    unittest.main()
