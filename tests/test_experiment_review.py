import calendar
import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader.experiment_registry import NAME, register, sha256
from autotrader.experiments import summary
from scripts import experiment_review as review
from test_experiment_registry import report as registry_fixture


class ExperimentReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.index = self.root / "scheduler-index.json"
        self.db = self.root / NAME
        self.config = {"fingerprint": "e" * 64, "roots": ["raw", "warehouse", "candles", str(self.root)]}
        self.receipts = {}

    def add(self, month, trades, *, marked=None, opened=False, drawdown=None, edit=None,
            implementation=None):
        start = date.fromisoformat(month + "-01")
        end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
        item = registry_fixture(month, end.isoformat())
        for details in item["reports"].values():
            net = sum(trades)
            m = net if marked is None else marked
            details["result"].update(
                trades=[{"net_points": value} for value in trades],
                realized_points=net,
                marked_points=m,
                max_marked_drawdown_points=max(0, -m) if drawdown is None else drawdown,
                open_position=opened,
            )
        if edit is not None:
            edit(item)
        item["summary"] = {key: summary(value) for key, value in item["reports"].items()}
        path = self.root / (month + ".json")
        path.write_text(json.dumps(item))
        receipt = sha256(path.read_bytes())
        self.assertEqual(register(path, month, implementation or self.config["fingerprint"], receipt), 5)
        self.receipts[month] = receipt
        self.write_index()
        return path

    def write_index(self):
        self.index.write_text(json.dumps({"config": self.config, "reports": self.receipts}))

    def evaluate(self, first="2016-12", last="2016-12"):
        return review.evaluate(self.root, first, last)

    def test_pool_trades_not_monthly_ratios_and_mark_open_positions(self):
        self.add("2016-12", [10, -2, 0], marked=5, opened=True, drawdown=4)
        self.add("2017-01", [-6], drawdown=6)
        result = self.evaluate(last="2017-01")
        self.assertEqual(result["months"], ["2016-12", "2017-01"])
        self.assertFalse(result["out_of_sample"])
        self.assertFalse(result["research_accepted"])
        self.assertFalse(result["capital_accounting"])
        self.assertEqual(len(result["candidates"]), 5)
        candidate = result["candidates"]["EXP-001"]
        self.assertEqual(candidate["configuration"]["lookback"], 20)
        metrics = candidate["summary"]
        for key, expected in {
            "closed_trades": 4, "winning_trades": 1, "losing_trades": 2,
            "flat_trades": 1, "winning_trade_points": 10, "losing_trade_points": 8,
            "realized_points": 2, "marked_points": -1, "profit_factor": 1.25,
            "win_rate": 0.25, "expectancy_points": 0.5, "open_month_ends": 1,
            "positive_marked_months": 1, "negative_marked_months": 1,
            "worst_month_marked_drawdown_points": 6,
            "month_end_marked_path_drawdown_points": 6,
        }.items():
            self.assertEqual(metrics[key], expected, key)
        self.assertEqual(metrics["extra_cost_fixed_closed_trades"]["2"], -6)
        self.assertEqual(result["provenance"][0]["report_sha256"], self.receipts["2016-12"])
        self.assertEqual(len(result["provenance"][0]["runs"]), 5)

    def test_read_only_including_repeatability(self):
        self.add("2016-12", [7])
        files = [self.index, self.db, self.root / "2016-12.json"]
        before = [path.read_bytes() for path in files]
        result = self.evaluate()
        self.assertEqual(result, self.evaluate())
        self.assertEqual(before, [path.read_bytes() for path in files])
        self.assertEqual(result["candidates"]["EXP-001"]["summary"]["profit_factor_status"], "no_losing_trades")

    def test_no_trades_has_undefined_ratios(self):
        self.add("2016-12", [])
        values = self.evaluate()["candidates"]["EXP-001"]["summary"]
        self.assertEqual(values["profit_factor_status"], "no_trades")
        for key in ("profit_factor", "expectancy_points", "win_rate"):
            self.assertIsNone(values[key])
        self.assertEqual(values["flat_marked_months"], 1)

    def test_actual_stress_pair_is_separate(self):
        def edit(item):
            target = item["reports"]["EXP-002-STRESS"]["result"]
            target.update(trades=[{"net_points": -3}], realized_points=-3,
                          marked_points=-3, max_marked_drawdown_points=3)
        self.add("2016-12", [7], edit=edit)
        result = self.evaluate()
        self.assertEqual(result["paired_stress"]["realized_points_delta"], -10)
        self.assertEqual(result["paired_stress"]["marked_points_delta"], -10)
        self.assertNotEqual(result["candidates"]["EXP-002"]["config_sha256"],
                            result["candidates"]["EXP-002-STRESS"]["config_sha256"])

    def test_missing_month_rejected(self):
        self.add("2016-12", [7])
        self.add("2017-02", [-7])
        with self.assertRaisesRegex(ValueError, "missing scheduler receipt: 2017-01"):
            self.evaluate(last="2017-02")

    def test_no_registry_does_not_create_one(self):
        self.receipts["2016-12"] = "a" * 64
        self.write_index()
        with self.assertRaises(sqlite3.OperationalError):
            self.evaluate()
        self.assertFalse(self.db.exists())

    def test_incomplete_registry_rejected(self):
        self.add("2016-12", [7])
        with sqlite3.connect(self.db) as conn:
            conn.execute("DELETE FROM runs WHERE candidate = 'EXP-002'")
        with self.assertRaisesRegex(ValueError, "registry mismatch"):
            self.evaluate()

    def test_tampered_record_rejected(self):
        self.add("2016-12", [7])
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE runs SET record = '{}' WHERE candidate = 'EXP-001'")
        with self.assertRaisesRegex(ValueError, "registry mismatch"):
            self.evaluate()

    def test_changed_report_rejected(self):
        path = self.add("2016-12", [7])
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.evaluate()

    def test_mixed_implementation_rejected(self):
        self.add("2016-12", [7])
        self.add("2017-01", [7], implementation="f" * 64)
        with self.assertRaisesRegex(ValueError, "registry mismatch: 2017-01"):
            self.evaluate(last="2017-01")

    def test_candidate_dataset_mismatch_rejected(self):
        def edit(item):
            item["reports"]["EXP-002"]["candle_sha256"] = "f" * 64
        self.add("2016-12", [7], edit=edit)
        with self.assertRaisesRegex(ValueError, "candidate inputs differ"):
            self.evaluate()

    def test_invalid_realized_accounting_rejected(self):
        def edit(item):
            item["reports"]["EXP-001"]["result"]["realized_points"] = 99
        self.add("2016-12", [7], edit=edit)
        with self.assertRaisesRegex(ValueError, "invalid monthly result accounting"):
            self.evaluate()

    def test_unrelated_new_receipt_does_not_invalidate_selected_scope(self):
        self.add("2016-12", [7])
        original = review._registry

        def snapshot_then_append(*args):
            rows = original(*args)
            self.add("2017-01", [-8])
            return rows

        with patch.object(review, "_registry", side_effect=snapshot_then_append):
            self.assertEqual(self.evaluate()["months"], ["2016-12"])

    def test_selected_receipt_changed_during_evaluation_rejected(self):
        self.add("2016-12", [7])
        original = review._registry

        def snapshot_then_change(*args):
            rows = original(*args)
            self.receipts["2016-12"] = "1" * 64
            self.write_index()
            return rows

        with patch.object(review, "_registry", side_effect=snapshot_then_change):
            with self.assertRaisesRegex(ValueError, "selected scheduler provenance changed"):
                self.evaluate()

    def test_development_boundaries_and_format(self):
        self.assertEqual(review.months("2024-11", "2024-12"), ["2024-11", "2024-12"])
        for first, last in (("2016-11", "2016-12"), ("2024-12", "2025-01"),
                            ("2017-02", "2017-01"), ("2017-1", "2017-02"),
                            ("2017-13", "2017-13")):
            with self.subTest(first=first, last=last), self.assertRaises(ValueError):
                review.months(first, last)


if __name__ == "__main__":
    unittest.main()
