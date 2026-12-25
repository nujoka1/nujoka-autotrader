import unittest
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import patch

from autotrader.market_conditions import TimedQuote
from autotrader.momentum_pullback import CompletedMid, MINUTE_MS, END_MS
from autotrader.pullback_market_gate import PullbackMarketGate, VARIANTS

MID = 220_001


def ms(day, hour, minute=0):
    return int(datetime.fromisoformat(day).replace(hour=hour, minute=minute,
               tzinfo=timezone.utc).timestamp()*1000)


def m1(open_ms, width=200, count=10):
    return CompletedMid(open_ms, open_ms+MINUTE_MS, 1, MID,
                        MID+width//2, MID-width//2, MID, count)


def q(stamp, spread=2, age=0):
    return TimedQuote(stamp, stamp-age, stamp, 110_000, 110_000+spread)


def feed_quotes(gate, first, spread=2, last_spread=None):
    for i in range(22):
        gate.update_quote(q(first+50*i, spread=(last_spread if i == 21
                           and last_spread is not None else spread)))
    return first+50*21


def warm(end, *, recent=200, reference=200, last_count=10):
    # 81 complete M15s (one prior close + 80 true ranges).
    gate = PullbackMarketGate()
    for i in range(81*15):
        b = m1(end-(81*15-i)*MINUTE_MS,
               reference if i < 61*15 else recent,
               last_count if i == 81*15-1 else 10)
        gate.update_m1(b, asof_ms=b.available_ms)
    return gate


class PullbackMarketGateTests(unittest.TestCase):
    def test_normal_overlap_market_passes_but_no_setup_no_authority(self):
        end = ms("2018-01-16",13,30)
        gate = warm(end)
        obs = gate.observe(feed_quotes(gate,end))
        self.assertEqual(obs.condition.volatility_band,"normal")
        self.assertEqual(obs.condition.status,"observations_ready")
        self.assertEqual(obs.session.bucket,"london+new_york")
        self.assertEqual([v.market_eligible for v in obs.variants],[True,True,False])
        self.assertEqual([v.variant for v in obs.variants],[v.name for v in VARIANTS])
        self.assertFalse(any(v.setup_eligible or v.trading_authorized for v in obs.variants))
        self.assertFalse(obs.news_checked)
        self.assertFalse(obs.trading_authorized)

    def test_high_only_and_overlap_are_independent_fixed_ablations(self):
        end = ms("2018-01-16",8,30)
        gate = warm(end,recent=400)
        obs = gate.observe(feed_quotes(gate,end))
        self.assertEqual(obs.condition.volatility_band,"high")
        self.assertEqual([v.market_eligible for v in obs.variants],[True,False,True])
        self.assertIn("outside_candidate_session",obs.variants[1].market_blockers)

    def test_low_and_extreme_regimes_abstain(self):
        end = ms("2018-01-16",13,30)
        for width, band in ((100,"low"),(600,"extreme")):
            with self.subTest(band=band):
                gate = warm(end,recent=width)
                obs = gate.observe(feed_quotes(gate,end))
                self.assertEqual(obs.condition.volatility_band,band)
                self.assertTrue(all("volatility_band_not_allowed" in v.market_blockers
                                    for v in obs.variants))
                self.assertFalse(any(v.market_eligible for v in obs.variants))

    def test_activity_reference_excludes_current_and_boundary_exact(self):
        end = ms("2018-01-16",13,30)
        for count, eligible in ((4,False),(5,True),(100,True)):
            gate = warm(end,last_count=count)
            obs = gate.observe(feed_quotes(gate,end))
            self.assertEqual(obs.prior_activity_samples,21)
            self.assertEqual(obs.prior_activity_median,10)
            self.assertEqual((obs.activity_ratio.numerator,obs.activity_ratio.denominator),
                             (count,10))
            self.assertEqual(obs.variants[0].market_eligible,eligible)

    def test_wide_and_expanding_spread_abstain_without_tuning(self):
        end = ms("2018-01-16",13,30)
        gate = warm(end)
        obs = gate.observe(feed_quotes(gate,end,last_spread=40))
        self.assertEqual(obs.condition.prior_spread_median_points,2)
        for variant in obs.variants:
            self.assertIn("spread_expansion",variant.market_blockers)
            self.assertIn("wide_spread",variant.market_blockers)
            self.assertFalse(variant.market_eligible)

    def test_stale_side_and_receipt_independently_block(self):
        end = ms("2018-01-16",13,30)
        gate = warm(end)
        now = feed_quotes(gate,end)
        obs = gate.observe(now+2001)
        self.assertIn("stale_quote_receipt",obs.variants[0].market_blockers)
        self.assertIn("stale_quote_side",obs.variants[0].market_blockers)
        gate = warm(end)
        gate.update_quote(q(end,age=2001))
        obs = gate.observe(end)
        self.assertIn("stale_quote_side",obs.variants[0].market_blockers)
        self.assertNotIn("stale_quote_receipt",obs.variants[0].market_blockers)

    def test_m1_stale_at_next_close_even_if_quote_fresh(self):
        end = ms("2018-01-16",13,30)
        gate = warm(end)
        gate.update_quote(q(end+MINUTE_MS))
        obs = gate.observe(end+MINUTE_MS)
        self.assertIn("stale_m1",obs.variants[0].market_blockers)
        self.assertNotIn("stale_quote_receipt",obs.variants[0].market_blockers)

    def test_session_dst_overlap_and_exact_edges(self):
        cases = [
            ("2018-01-15",8,0,True,False),
            ("2018-01-15",13,0,True,True),
            ("2018-03-19",12,0,True,True),  # US DST before London
            ("2018-07-16",7,0,True,False),
            ("2018-07-16",12,0,True,True),
            ("2018-07-16",16,0,True,False),  # London closes
            ("2018-07-16",21,0,False,False), # New York closes
        ]
        for day, hour, minute, broad, narrow in cases:
            with self.subTest(day=day,hour=hour):
                obs = PullbackMarketGate().observe(ms(day,hour,minute))
                self.assertEqual("outside_candidate_session" not in
                                 obs.variants[0].market_blockers,broad)
                self.assertEqual("outside_candidate_session" not in
                                 obs.variants[1].market_blockers,narrow)

    def test_weekend_weekly_transition_and_rollover_are_explicit_blockers(self):
        for day,hour,minute,reason in (
                ("2018-01-13",12,0,"weekend_proxy"),
                ("2018-01-12",21,45,"weekly_transition_proxy"),
                ("2018-01-15",21,45,"daily_rollover_proxy")):
            obs = PullbackMarketGate().observe(ms(day,hour,minute))
            self.assertTrue(all(reason in v.market_blockers for v in obs.variants))

    def test_no_partial_m15_and_actual_availability(self):
        start = ms("2018-01-16",13)
        gate = PullbackMarketGate()
        for i in range(15):
            b = m1(start+i*MINUTE_MS)
            gate.update_m1(b,asof_ms=b.available_ms+7)
            obs = gate.observe(b.available_ms+7)
            if i < 14:
                self.assertIn("missing_completed_bar",obs.condition.data_issues)
            else:
                self.assertEqual(obs.condition.bar_availability_delay_ms,7)
                self.assertEqual(obs.condition.completed_true_ranges,0)
                self.assertNotIn("missing_completed_bar",obs.condition.data_issues)

    def test_missing_minute_resets_all_references_and_partial_buckets(self):
        end = ms("2018-01-16",13,30)
        gate = warm(end)
        now = feed_quotes(gate,end)
        self.assertTrue(gate.observe(now).variants[0].market_eligible)
        b = m1(end+MINUTE_MS)
        gap = gate.update_m1(b,asof_ms=b.available_ms)
        self.assertTrue(gap.gap_reset)
        obs = gate.observe(b.available_ms)
        self.assertEqual(obs.prior_activity_samples,0)
        self.assertIsNone(obs.prior_activity_median)
        self.assertIn("missing_completed_bar",obs.condition.data_issues)
        self.assertIn("missing_quote",obs.condition.data_issues)
        self.assertIsNone(obs.setup)
        self.assertFalse(any(v.market_eligible for v in obs.variants))

    def test_missing_zero_volatility_and_spread_warmup_never_pass(self):
        now = ms("2018-01-16",13,30)
        blank = PullbackMarketGate().observe(now)
        self.assertIn("missing_m1",blank.variants[0].market_blockers)
        self.assertIn("activity_reference_warmup",blank.variants[0].market_blockers)
        gate = warm(now,reference=0)
        obs = gate.observe(feed_quotes(gate,now))
        self.assertIn("zero_volatility_reference",obs.variants[0].market_blockers)
        gate = warm(now)
        gate.update_quote(q(now))
        obs = gate.observe(now)
        self.assertIn("spread_reference_warmup",obs.variants[0].market_blockers)

    def test_future_duplicate_and_backward_clock_rejected_without_mutation(self):
        start = ms("2018-01-16",13)
        gate = PullbackMarketGate()
        b = m1(start)
        with self.assertRaises(ValueError):
            gate.update_m1(b,asof_ms=b.available_ms-1)
        gate.update_m1(b,asof_ms=b.available_ms)
        before = gate.observe(b.available_ms)
        with self.assertRaises(ValueError):
            gate.update_m1(b,asof_ms=b.available_ms)
        with self.assertRaises(ValueError):
            gate.update_quote(q(b.available_ms-1))
        with self.assertRaises(ValueError):
            gate.observe(b.available_ms-1)
        with self.assertRaises(ValueError):
            gate.observe(END_MS)
        self.assertEqual(gate.observe(b.available_ms),before)

    def test_active_setup_combines_with_current_context_and_cannot_survive_expiry(self):
        end = ms("2018-01-16",13)
        gate = warm(end)
        for i in range(15):
            b = m1(end+i*MINUTE_MS,width=20)
            gate.update_m1(b,asof_ms=b.available_ms)
        for i in range(15):
            center = MID+20*i
            half = 40 if i >= 12 else 12
            stamp = end+(15+i)*MINUTE_MS
            b = CompletedMid(stamp,stamp+MINUTE_MS,1,center-half,center+half,
                             center-half,center+half,10)
            gate.update_m1(b,asof_ms=b.available_ms)
        peak = b.high_x2
        stamp = end+30*MINUTE_MS
        b = CompletedMid(stamp,stamp+MINUTE_MS,1,peak-70,peak-10,
                         peak-70,peak-10,10)
        setup = gate.update_m1(b,asof_ms=b.available_ms).setup
        self.assertIsNotNone(setup)
        obs = gate.observe(feed_quotes(gate,b.available_ms))
        self.assertEqual(obs.setup,setup)
        self.assertTrue(obs.variants[0].setup_eligible)
        self.assertFalse(obs.trading_authorized)
        expired = gate.observe(setup.expires_ms)
        self.assertIn("setup_expired",expired.variants[0].setup_blockers)
        self.assertFalse(any(v.setup_eligible for v in expired.variants))

    def test_partial_initial_bucket_is_discarded(self):
        start = ms("2018-01-16",13)
        gate = PullbackMarketGate()
        for i in range(1,30):
            b = m1(start+i*MINUTE_MS)
            gate.update_m1(b,asof_ms=b.available_ms)
            obs = gate.observe(b.available_ms)
            if i < 29:
                self.assertIn("missing_completed_bar",obs.condition.data_issues)
        self.assertNotIn("missing_completed_bar",obs.condition.data_issues)
        self.assertEqual(obs.condition.bar_age_ms,0)

    def test_receipt_gap_and_midpoint_jump_independently_block(self):
        end = ms("2018-01-16",13,30)
        gate = warm(end)
        now = feed_quotes(gate,end)
        gate.update_quote(TimedQuote(now+50,now+50,now+50,110_200,110_202))
        obs = gate.observe(now+50)
        self.assertIn("large_midpoint_jump",obs.variants[0].market_blockers)
        gate.update_quote(q(now+6000))
        obs = gate.observe(now+6000)
        self.assertIn("receipt_gap",obs.variants[0].market_blockers)
        self.assertIn("spread_reference_warmup",obs.variants[0].market_blockers)

    def test_policy_identity_bound_to_session_tz_rules(self):
        now = ms("2018-01-16",13)
        a = PullbackMarketGate().observe(now)
        b = PullbackMarketGate().observe(now)
        self.assertEqual(a.policy_sha256,b.policy_sha256)
        from autotrader.market_sessions import _load_rules
        def altered(zone):
            z,digest = _load_rules(zone)
            return z, ("0"*64 if zone == "Europe/London" else digest)
        with patch("autotrader.market_sessions._load_rules",side_effect=altered):
            c = PullbackMarketGate().observe(now)
        self.assertNotEqual(a.policy_sha256,c.policy_sha256)

    def test_future_suffix_cannot_change_earlier_observation(self):
        end = ms("2018-01-16",13,30)
        gate = warm(end)
        now = feed_quotes(gate,end)
        before = gate.observe(now)
        gate.update_quote(q(now+100,spread=50))
        after = gate.observe(now+100)
        self.assertTrue(before.variants[0].market_eligible)
        self.assertFalse(after.variants[0].market_eligible)
        self.assertEqual(before, warm_observation(end))


def warm_observation(end):
    gate = warm(end)
    return gate.observe(feed_quotes(gate,end))


if __name__ == "__main__":
    unittest.main()
