import unittest
from decimal import Decimal as D
from autotrader.alpha_diagnostics import ClosedTrade, summarize
from autotrader.cost_accounting import RoundTrip


def fixture(exit_fill, risk="1", direction=1):
    return ClosedTrade(RoundTrip(D("1000"), D("1.1000"), D(exit_fill),
                                 D("0.2"), D("-0.1"), direction), D(risk))


class AlphaDiagnosticsTests(unittest.TestCase):
    def test_costs_and_r_use_initial_risk_not_realized_loss(self):
        # Net wins/losses: 1.7, -1.3, 0.7 USD.
        rows = [fixture("1.1020"), fixture("1.0990", "2"), fixture("1.1010")]
        result = summarize(rows)
        self.assertEqual(result["net_usd"], D("1.1"))
        self.assertEqual(result["net_r"], D("1.75"))
        self.assertEqual(result["expectancy_r"], D("1.75") / 3)
        self.assertEqual(result["profit_factor"], D("2.4") / D("1.3"))
        self.assertEqual(result["closed_pnl_drawdown_usd"], D("1.3"))
        self.assertFalse(result["marked_to_market_drawdown_verified"])
        self.assertFalse(result["research_accepted"])
        self.assertFalse(result["trading_authorized"])

    def test_loss_before_first_profit_counts_as_drawdown(self):
        result = summarize([fixture("1.0990"), fixture("1.1020")])
        self.assertEqual(result["closed_pnl_drawdown_usd"], D("1.3"))

    def test_short_and_outlier_removal(self):
        result = summarize([fixture("1.0990", direction=-1), fixture("1.0990")])
        self.assertEqual(result["net_usd"], D("-0.6"))
        self.assertEqual(result["outlier_diagnostics_usd"]["without_top_five"]["net"], D("-1.3"))

    def test_empty_and_all_winning_results_do_not_invent_ratio(self):
        empty = summarize([])
        self.assertEqual(empty["net_usd"], D("0"))
        self.assertIsNone(empty["expectancy_r"])
        self.assertIsNone(empty["profit_factor"])
        self.assertIsNone(summarize([fixture("1.1020")])["profit_factor"])

    def test_bad_initial_risk_rejected(self):
        for risk in ("0", "-1", "NaN", "Infinity"):
            with self.subTest(risk=risk), self.assertRaises(ValueError):
                summarize([fixture("1.1020", risk)])
