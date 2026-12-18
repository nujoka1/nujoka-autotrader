import calendar
import json
import tempfile
import unittest
from dataclasses import asdict
from datetime import date
from pathlib import Path

from autotrader.robustness import evaluate, matrix, _choose


def fixture(month, points, implementation="a"*64):
    first = date.fromisoformat(month+"-01")
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    stamp = (first-date(1970,1,1)).days*86400000
    variants, spreads = matrix()
    reports = {}
    for key, (lookback, stop, target, costs, regime, direction) in variants.items():
        net = points.get(key, -5)
        trade = {"entry_ms": stamp+1, "exit_ms": stamp+2, "side": 1,
                 "entry": 100000, "exit": 100000+net+costs.commission_points,
                 "gross_points": net+costs.commission_points, "net_points": net}
        reports[key] = {"lookback": lookback, "stop_points": stop, "target_points": target,
                        "costs": asdict(costs), "regime_filter": regime, "direction": direction,
                        "strategy": "m15_mid_breakout_regime_v1" if regime else "m15_mid_breakout_v1",
                        "extra_spread_points": spreads[key], "start": str(first), "end_inclusive": str(last),
                        "ticks": 30, "tick_sha256": "b"*64, "candle_sha256": "c"*64,
                        "research_accepted": False, "calendar_reconciled": False, "capital_accounting": False,
                        "result": {"trades": [trade], "realized_points": net, "marked_points": net,
                                   "max_marked_drawdown_points": max(-net, 0), "open_position": False}}
    return {"protocol": "robustness_month_v1", "month": month,
            "implementation_sha256": implementation, "warehouse_manifest_sha256": "d"*64,
            "candle_manifest_sha256": "e"*64, "research_accepted": False,
            "calendar_reconciled": False, "capital_accounting": False, "reports": reports}


class RobustnessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.start = date(2016,12,1)
        self.end = date(2017,4,1)
        self.chosen = "EXP-001/center"
        self.other = "EXP-002/target-high"
        for month in ("2016-12", "2017-01", "2017-02"):
            self.write(month, {self.chosen+"/BASE": 10})
        self.write("2017-03", {self.other+"/BASE": 999})

    def write(self, month, points, **kwargs):
        path = self.root/(month+".json")
        path.write_text(json.dumps(fixture(month, points, **kwargs)))
        return path

    def run_eval(self, **kwargs):
        return evaluate(self.root, self.start, self.end, train=2, test=1,
                        minimum_trades=kwargs.get("minimum_trades", 2))

    def test_grid_bounded_and_stress(self):
        variants, spreads = matrix()
        self.assertEqual(len(variants), 28)
        self.assertEqual(spreads[self.chosen+"/COMBINED"], 10)
        self.assertEqual(variants[self.chosen+"/COMBINED"][3].latency_ms, 500)

    def test_test_scores_do_not_select_and_stress_uses_same_variant(self):
        result = self.run_eval()
        self.assertEqual([f["selected"] for f in result["folds"]], [self.chosen]*2)
        self.assertEqual(result["selected_assessment"]["BASE"]["realized_points"], 5)
        self.assertEqual(result["selected_assessment"]["COMBINED"]["realized_points"], -10)
        self.assertEqual(result["assessment_months"], ["2017-02", "2017-03"])
        self.assertFalse(result["holdout_executed"])
        self.write("2017-03", {self.other+"/BASE": -999, self.chosen+"/BASE": 100})
        changed = self.run_eval()
        self.assertEqual([f["selected"] for f in changed["folds"]], [self.chosen]*2)

    def test_minimum_trade_gate_selects_cash(self):
        result = self.run_eval(minimum_trades=3)
        self.assertTrue(all(f["selected"] == "cash" for f in result["folds"]))
        self.assertEqual(result["selected_assessment"]["BASE"]["realized_points"], 0)

    def test_missing_or_mixed_month_fails(self):
        self.write("2017-03", {}, implementation="f"*64)
        with self.assertRaisesRegex(ValueError, "mixed implementation"):
            self.run_eval()
        (self.root/"2017-03.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.run_eval()

    def test_invalid_config_fails(self):
        path = self.root/"2017-01.json"
        value = json.loads(path.read_text())
        value["reports"][self.chosen+"/BASE"]["lookback"] = 99
        path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "configuration"):
            self.run_eval()

    def test_cash_tie_center_preference_and_holdout(self):
        row = ([10], {})
        scores = {"EXP-001/lookback-high/BASE": row, "EXP-001/center/BASE": row}
        self.assertEqual(_choose({"a": scores}, ["a"], 1)[0], self.chosen)
        self.assertEqual(_choose({"a": {k: ([0], {}) for k in scores}}, ["a"], 1)[0], "cash")
        with self.assertRaises(ValueError):
            evaluate(self.root, self.start, date(2025,2,1))
