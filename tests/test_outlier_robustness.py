import unittest
from decimal import Decimal as D
from autotrader.outlier_robustness import diagnose

class OutlierRobustnessTests(unittest.TestCase):
    def test_lottery_like_positive_total(self):
        r = diagnose([D(100)] + [D(-1)] * 50)
        self.assertEqual(r["net"], D(50))
        self.assertEqual(r["without_top_five"]["net"], D(-50))
        self.assertEqual(r["without_top_five_percent"]["gross_profit_share"], D(1))

    def test_distributed_positive_returns(self):
        r = diagnose([D(2)] * 50 + [D(-1)] * 50)
        self.assertEqual(r["without_top_five"]["net"], D(40))
        self.assertEqual(r["without_top_five_percent"]["removed"], 5)

    def test_no_winners_and_no_remaining(self):
        self.assertIsNone(diagnose([D(-1)])["without_top_five"]["gross_profit_share"])
        self.assertIsNone(diagnose([D(1)])["without_top_five"]["expectancy"])

    def test_invalid_inputs(self):
        for values in ([], [D("NaN")], [1.0]):
            with self.assertRaises(ValueError):
                diagnose(values)
