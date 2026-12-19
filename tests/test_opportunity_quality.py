import unittest
from dataclasses import replace
from datetime import datetime, timezone, timedelta

from autotrader.opportunity_evidence import OpportunityEvidence
from autotrader.opportunity_quality import assess_economics
from autotrader.opportunity_gate import OpportunityPolicy, assess_opportunity
from autotrader.opportunity_ranking import rank_opportunities

UTC = timezone.utc
NOW = datetime(2020, 2, 1, tzinfo=UTC)
DIGEST = "a" * 64
POLICY = OpportunityPolicy(100, 50, 4, DIGEST)
CONTEXT = dict(observed_regime="trend", conditions_status="observations_ready",
               calendar_status="clear")


def fixture(**changes):
    values = dict(candidate_id="a", strategy_sha256=DIGEST,
                  config_sha256=DIGEST, dataset_sha256=DIGEST,
                  evaluation_sha256=DIGEST, protocol_sha256=DIGEST,
                  evaluation_start=datetime(2019, 1, 1, tzinfo=UTC),
                  evaluation_end=datetime(2020, 1, 1, tzinfo=UTC),
                  available_at=NOW, horizon_bars=4, trade_count=100,
                  gross_mean_points=40, gross_lower_points=30,
                  cost_mean_points=10, cost_upper_points=20,
                  downside_loss_points=50, regime_id="trend")
    values.update(changes)
    return OpportunityEvidence(**values)


class OpportunityTests(unittest.TestCase):
    def test_invalid_evidence(self):
        for changes in (
            dict(trade_count=True), dict(trade_count=0),
            dict(gross_lower_points=41), dict(cost_mean_points=-1),
            dict(cost_upper_points=9), dict(downside_loss_points=-1),
            dict(dataset_sha256="bad"), dict(horizon_bars=0),
            dict(available_at=datetime(2025, 1, 1, tzinfo=UTC)),
            dict(evaluation_end=NOW + timedelta(days=1)),
            dict(available_at=NOW.replace(tzinfo=None)),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                fixture(**changes)

    def test_economics(self):
        result = assess_economics(fixture(), NOW)
        self.assertEqual((result.net_mean_points, result.conservative_net_points),
                         (30, 10))
        self.assertEqual(result.status, "screen_pass")
        self.assertFalse(result.trading_authorized)

    def test_future_evidence(self):
        result = assess_economics(fixture(), NOW - timedelta(seconds=1))
        self.assertEqual(result.reason, "evidence_not_yet_available")
        self.assertIsNone(result.net_mean_points)

    def test_cost_boundaries(self):
        for changes, status in (
            (dict(cost_upper_points=30), "abstain"),
            (dict(cost_upper_points=31), "abstain"),
            (dict(cost_mean_points=40, cost_upper_points=40), "reject"),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(assess_economics(fixture(**changes), NOW).status, status)

    def test_gate_evidence(self):
        for changes, reason in (
            (dict(protocol_sha256="b"*64), "protocol_mismatch"),
            (dict(horizon_bars=5), "horizon_mismatch"),
            (dict(trade_count=99), "insufficient_sample"),
            (dict(downside_loss_points=51), "downside_exceeds_policy"),
            (dict(regime_id="range"), "regime_mismatch"),
        ):
            with self.subTest(changes=changes):
                result = assess_opportunity(fixture(**changes), NOW, POLICY, **CONTEXT)
                self.assertEqual(result.reason, reason)
                self.assertFalse(result.trading_authorized)

    def test_gate_context(self):
        for changes in (dict(calendar_status="blocked"),
                        dict(calendar_status="unverified"),
                        dict(conditions_status="stress_proxy"),
                        dict(observed_regime="unknown")):
            with self.subTest(changes=changes):
                result = assess_opportunity(fixture(), NOW, POLICY,
                                            **(CONTEXT | changes))
                self.assertEqual(result.status, "abstain")

    def test_gate_exact_boundaries(self):
        result = assess_opportunity(fixture(), NOW, POLICY, **CONTEXT)
        self.assertEqual(result.status, "screen_pass")
        self.assertFalse(result.trading_authorized)

    def test_ranking_order_and_ties(self):
        a = fixture()
        b = fixture(candidate_id="b", gross_lower_points=35)
        c = fixture(candidate_id="c", downside_loss_points=49)
        for items in ((a,b,c), (c,a,b)):
            result = rank_opportunities(items, NOW, POLICY, **CONTEXT)
            self.assertEqual(result.ranked_candidates, ("b","c","a"))
            self.assertFalse(result.trading_authorized)
        d = replace(a, candidate_id="d")
        self.assertEqual(rank_opportunities((d,a), NOW, POLICY, **CONTEXT)
                         .ranked_candidates, ("a","d"))

    def test_cash_benchmark(self):
        result = rank_opportunities((fixture(cost_upper_points=30),),
                                    NOW, POLICY, **CONTEXT)
        self.assertEqual(result.reason, "cash_benchmark")
        self.assertEqual(result.ranked_candidates, ())
        self.assertEqual(rank_opportunities((), NOW, POLICY, **CONTEXT).status,
                         "abstain")

    def test_incomparable_and_duplicates(self):
        a = fixture()
        b = fixture(candidate_id="b", dataset_sha256="b"*64)
        self.assertEqual(rank_opportunities((a,b), NOW, POLICY, **CONTEXT).reason,
                         "incomparable_evidence")
        with self.assertRaises(ValueError):
            rank_opportunities((a,a), NOW, POLICY, **CONTEXT)

    def test_restricted_assessment(self):
        with self.assertRaises(ValueError):
            assess_economics(fixture(), datetime(2025, 1, 1, tzinfo=UTC))


if __name__ == "__main__":
    unittest.main()
