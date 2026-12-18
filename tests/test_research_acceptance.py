import unittest
from copy import deepcopy
from autotrader.research_acceptance import screen


def assessment():
    metrics = {"trades": 300, "realized_points": 1000,
               "gross_winning_net_points": 3000, "gross_losing_net_points": 2000,
               "profit_factor": 1.5, "stitched_closed_trade_drawdown_points": 500,
               "months_with_open_positions": 0}
    return {"protocol": "rolling_development_robustness_v1",
            "train_months": 24, "test_months": 6, "minimum_training_trades": 30,
            "research_accepted": False, "calendar_reconciled": False,
            "capital_accounting": False, "holdout_executed": False, "continuous_replay": False,
            "assessment_months": list(range(24)),
            "folds": [{"assessment": {"BASE": {"realized_points": 250},
                                      "COMBINED": {"realized_points": 250}}} for _ in range(4)],
            "selected_assessment": {"BASE": deepcopy(metrics), "COMBINED": deepcopy(metrics)}}


class AcceptanceTests(unittest.TestCase):
    def test_screen_pass_never_authorizes(self):
        result = screen(assessment())
        self.assertEqual(result["development_status"], "screen_passed")
        self.assertFalse(result["research_accepted"])
        self.assertFalse(result["live_trading_authorized"])
        self.assertEqual(result["acceptance_status"], "not_accepted")
        self.assertTrue(result["blocking_evidence"])

    def test_sample_gate(self):
        a = assessment()
        a["selected_assessment"]["BASE"]["trades"] = 199
        self.assertEqual(screen(a)["development_status"], "insufficient_evidence")

    def test_loss_under_stress(self):
        a = assessment()
        a["selected_assessment"]["COMBINED"]["realized_points"] = -1
        self.assertEqual(screen(a)["development_status"], "screen_failed")

    def test_open_position_blocks(self):
        a = assessment()
        a["selected_assessment"]["COMBINED"]["months_with_open_positions"] = 1
        self.assertEqual(screen(a)["development_status"], "insufficient_evidence")

    def test_undefined_pf_fails(self):
        a = assessment()
        a["selected_assessment"]["BASE"]["gross_losing_net_points"] = 0
        a["selected_assessment"]["BASE"]["profit_factor"] = None
        self.assertEqual(screen(a)["development_status"], "screen_failed")

    def test_invalid_flags_fail(self):
        a = assessment()
        a["holdout_executed"] = True
        with self.assertRaises(ValueError):
            screen(a)
