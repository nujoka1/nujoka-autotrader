import unittest
from decimal import Decimal as D
from test_replay import bars
from autotrader.backtest import evaluate, compare

class BacktestTests(unittest.TestCase):
    def test_delayed_fill(self):
        result = evaluate(bars([1,1,2,4,5]), "trend", 2, D("0.1"))
        self.assertEqual(result.intervals, 1)
        self.assertEqual(result.gross, D(1))
        self.assertEqual(result.net, D("0.9"))
    def test_loss_and_drawdown(self):
        result = evaluate(bars([1,1,2,4,3]), "trend", 2, D("0.1"))
        self.assertEqual(result.losses, 1)
        self.assertEqual(result.max_drawdown, D("1.1"))
    def test_no_fill_without_future_interval(self):
        self.assertEqual(evaluate(bars([1,1,2,4]), "trend", 2).intervals, 0)
    def test_costs(self):
        result = evaluate(bars([1,1,2,4,5,6]), "trend", 2, D("0.1"))
        self.assertEqual(result.costs, D("0.2"))
        self.assertEqual(result.net, result.gross-result.costs)
    def test_invalid_cost(self):
        with self.assertRaises(ValueError):
            evaluate([], "trend", 2, D("-1"))
    def test_comparison_generator(self):
        self.assertEqual(compare(iter(bars([1,1,2,4,5])),2), compare(bars([1,1,2,4,5]),2))
    def test_no_signals(self):
        self.assertEqual(evaluate(bars([1]*8), "trend", 2).net, D(0))
