import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from autotrader.execution_stress import metrics, publish, run, scenario_configs
from autotrader.experiments import configs
from autotrader.tick_execution import Costs, Intent, Tick, replay, replay_many


class StressTests(unittest.TestCase):
    def test_frozen_matrix_and_existing_stress_equivalence(self):
        variants, spreads = scenario_configs()
        self.assertEqual(len(variants), 24)
        self.assertEqual(variants["EXP-002/COMMISSION"], configs()["EXP-002-STRESS"])
        self.assertEqual(variants["EXP-001/BASE"], configs()["EXP-001"])
        self.assertEqual(spreads["EXP-001/COMBINED"], 10)
        self.assertEqual(variants["EXP-001/COMBINED"][3].latency_ms, 500)

    def test_wide_spread_rejects_entries_without_changing_base(self):
        ticks = [Tick(1, 1000, 1002), Tick(102, 1000, 1002)]
        intents = [Intent(0, 1, 10, 20)]
        costs = Costs(1, 0, 0, 10, 100)
        result = replay_many(iter(ticks), {"base": (intents, costs), "wide": (intents, costs)},
                             extra_spread_points={"base": 0, "wide": 10})
        self.assertEqual(result["base"], replay(ticks, intents, costs))
        self.assertTrue(result["base"]["open_position"])
        self.assertFalse(result["wide"]["open_position"])
        self.assertEqual(result["wide"]["expired_entries"], 1)

    def test_symmetric_widening_changes_actual_fill_and_stop(self):
        ticks = [Tick(1, 1000, 1002), Tick(2, 995, 997), Tick(3, 994, 996)]
        intents = [Intent(0, 1, 10, 50)]
        costs = Costs(1, 0, 0, 20, 100)
        result = replay_many(ticks, {"base": (intents, costs), "wide": (intents, costs)},
                             extra_spread_points={"base": 0, "wide": 10})
        self.assertTrue(result["base"]["open_position"])
        trade = result["wide"]["trades"][0]
        self.assertEqual((trade.entry, trade.exit, trade.net_points, trade.reason),
                         (1007, 989, -18, "stop"))

    def test_latency_changes_entry_and_exit(self):
        ticks = [Tick(1, 1000, 1002), Tick(5, 1010, 1012),
                 Tick(10, 1040, 1042), Tick(15, 1050, 1052)]
        intents = [Intent(0, 1, 10, 20)]
        c = Costs(1, 0, 0, 10, 100)
        fast = replay(ticks, intents, c)["trades"][0]
        slow = replay(ticks, intents, replace(c, latency_ms=5))["trades"][0]
        self.assertEqual((fast.entry_ms, slow.entry_ms), (1, 5))
        self.assertNotEqual(fast.net_points, slow.net_points)

    def test_commission_changes_net_not_fills_and_slippage_changes_fills(self):
        ticks = [Tick(1, 1000, 1002), Tick(2, 1040, 1042), Tick(3, 1050, 1052)]
        intents = [Intent(0, 1, 10, 20)]
        c = Costs(1, 0, 0, 10, 100)
        base = replay(ticks, intents, c)["trades"][0]
        commission = replay(ticks, intents, replace(c, commission_points=10))["trades"][0]
        slip = replay(ticks, intents, replace(c, slippage_points=3))["trades"][0]
        self.assertEqual(commission.gross_points, base.gross_points)
        self.assertEqual(commission.net_points, base.net_points-10)
        self.assertEqual((slip.entry, slip.exit), (base.entry+3, base.exit-3))

    def test_invalid_spread_mapping(self):
        for bad in ({}, {"x": True}, {"x": 1}, {"x": -2}, {"x": 0, "y": 0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replay_many([], {"x": ([], Costs())}, extra_spread_points=bad)

    def test_metrics_fixed_trade_threshold(self):
        for points, expected in (([10, -2], 4), ([-2], None), ([], None), ([0], 0)):
            result = {"trades": [{"net_points": n} for n in points],
                      "marked_points": sum(points), "max_marked_drawdown_points": 2,
                      "open_position": False, "expired_entries": 1, "ignored_signals": 0,
                      "future_signals": 0, "pending_entry": False, "pending_exit": False}
            item = {"result": result}
            self.assertEqual(metrics(item, item)["break_even_extra_points_per_closed_trade"], expected)

    def test_publication_exclusive_and_invalid_period(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "report.json"
            publish(path, {"ok": True})
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                publish(path, {"ok": False})
            self.assertEqual(before, path.read_bytes())
            self.assertEqual(list(root.iterdir()), [path])
            for invalid in (date(2016, 12, 2), date(2025, 1, 1)):
                with self.assertRaises(ValueError):
                    run(root, root, invalid)
