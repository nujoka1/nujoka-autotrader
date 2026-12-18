import unittest
from datetime import date

from autotrader.regime_analysis import UNKNOWN, at_entry, attribute, observations
from autotrader.regime import PERIOD


def bars(steps, start=0, initial=200000):
    price = initial
    rows = [(start, price, price, price, price, 1)]
    for i, step in enumerate(steps, 1):
        prior, price = price, price + step
        rows.append((start+i*PERIOD, prior, max(prior, price), min(prior, price), price, 1))
    return rows


class RegimeAnalysisTests(unittest.TestCase):
    def test_independent_trend_and_volatility(self):
        for steps, expected in (
            ([10]*60, ("bull", "normal")),
            ([-10]*60, ("bear", "normal")),
            ([10, -10]*30, ("range", "normal")),
            ([10]*40+[100]*20, ("bull", "high")),
            ([100]*40+[10]*20, ("bull", "low")),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(observations(bars(steps))[61*PERIOD][:2], expected)

    def test_warmup_and_entry_boundary(self):
        rows = bars([10]*60)
        labels = observations(rows)
        self.assertEqual(at_entry(labels, 61*PERIOD-1), UNKNOWN)
        self.assertEqual(at_entry(labels, 61*PERIOD), ("bull", "normal", "unknown"))
        self.assertEqual(at_entry(labels, 61*PERIOD+1), ("bull", "normal", "unknown"))
        self.assertEqual(at_entry(labels, 62*PERIOD), UNKNOWN)

    def test_prefix_invariance_and_transitions(self):
        prefix = bars([10]*61)
        extra = bars([100]*20, start=61*PERIOD, initial=prefix[-1][4])[1:]
        earlier = observations(prefix)
        later = observations(prefix+extra)
        self.assertEqual(earlier, {k: later[k] for k in earlier})
        self.assertEqual(earlier[62*PERIOD][2], "stable")
        self.assertIn("changed", [v[2] for k, v in later.items() if k not in earlier])

    def test_gap_does_not_forward_fill_and_resets(self):
        prefix = bars([10]*60)
        later = bars([10]*60, start=65*PERIOD, initial=prefix[-1][4])
        labels = observations(prefix+later)
        self.assertEqual(at_entry(labels, 62*PERIOD), UNKNOWN)
        self.assertEqual(at_entry(labels, 66*PERIOD), UNKNOWN)
        self.assertEqual(at_entry(labels, 126*PERIOD), ("bull", "normal", "unknown"))

    def test_partition_arithmetic_unknown_and_open_position(self):
        first, last = date(2016,12,1), date(2016,12,31)
        start = (first-date(1970,1,1)).days * 86400000
        labels = {start+PERIOD: ("bull", "high", "changed"),
                  start+2*PERIOD: ("bear", "normal", "stable")}
        trade_points = [9, -4, 2]
        trades = []
        for i, points in enumerate(trade_points, 1):
            trades.append({"entry_ms": start+i*PERIOD+1, "exit_ms": start+i*PERIOD+2,
                           "side": 1, "entry": 100000, "exit": 100003+points,
                           "gross_points": points+3, "net_points": points})
        item = {"costs": {"commission_points": 3},
                "result": {"trades": trades, "realized_points": 7, "marked_points": 5,
                           "max_marked_drawdown_points": 5, "open_position": True}}
        result = attribute(item, labels, first, last)
        self.assertEqual(result["total"]["realized_points"], 7)
        self.assertTrue(result["open_position_excluded"])
        self.assertEqual(result["by_trend"]["unknown"]["closed_trades"], 1)
        self.assertEqual(result["by_joint_regime"]["bull/high"]["realized_points"], 9)
        self.assertIsNone(result["by_trend"]["range"]["expectancy_points"])
        for dimension in ("by_trend", "by_volatility", "by_transition", "by_joint_regime"):
            self.assertEqual(sum(v["closed_trades"] for v in result[dimension].values()), 3)
            self.assertEqual(sum(v["realized_points"] for v in result[dimension].values()), 7)
        item["result"]["trades"][0]["net_points"] = 99
        with self.assertRaises(ValueError):
            attribute(item, labels, first, last)
