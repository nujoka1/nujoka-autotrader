"""Synthetic price/availability fixtures only, not calibration or results."""
from dataclasses import FrozenInstanceError
from datetime import datetime,timezone,timedelta
from fractions import Fraction
import unittest

from autotrader.market_conditions import (
    MarketConditions,ClosedMidBar,TimedQuote,POLICY,POLICY_SHA256,START_MS,END_MS,Ratio,
)

EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)
T0=(datetime(2018,1,12,tzinfo=timezone.utc)-EPOCH)//timedelta(milliseconds=1)
P=POLICY.period_ms
CLOSE=220000


def bar(index,width=200,delay=0):
    start=T0+index*P
    return ClosedMidBar(start,start+P+delay,CLOSE,CLOSE+width//2,CLOSE-width//2,CLOSE,100)


def fill_bars(tracker,recent=200,reference=200):
    for i in range(81):
        tracker.update_bar(bar(i,reference if i<=60 else recent))
    return bar(80).available_ms


def quote(stamp,spread=2,mid_move=0,bid_age=0,ask_age=0):
    bid=110000+mid_move
    return TimedQuote(stamp,stamp-bid_age,stamp-ask_age,bid,bid+spread)


def fill_quotes(tracker,stamp,spread=2):
    for i in range(21):
        tracker.update_quote(quote(stamp+i*100,spread))
    return stamp+2100


class VolatilityTests(unittest.TestCase):
    def test_warmup_requires_nonoverlapping_reference_and_recent_ranges(self):
        m=MarketConditions()
        for i in range(80):
            m.update_bar(bar(i))
        report=m.observe(bar(79).available_ms)
        self.assertEqual(report.completed_true_ranges,79)
        self.assertEqual(report.volatility_band,"unknown")
        self.assertIn("volatility_warmup",report.data_issues)
        m.update_bar(bar(80))
        self.assertEqual(m.observe(bar(80).available_ms).volatility_band,"normal")

    def test_exact_ratio_bands_and_doubled_point_arithmetic(self):
        for width,expected in ((100,"low"),(150,"low"),(152,"normal"),
                               (298,"normal"),(300,"high"),(598,"high"),(600,"extreme")):
            with self.subTest(width=width):
                m=MarketConditions()
                now=fill_bars(m,recent=width)
                result=m.observe(now)
                self.assertEqual(result.volatility_band,expected)
                self.assertEqual(Fraction(result.volatility_ratio.numerator,result.volatility_ratio.denominator),
                                 Fraction(width,200))
                self.assertEqual(Fraction(result.recent_atr_points.numerator,result.recent_atr_points.denominator),
                                 Fraction(width,2))
                self.assertEqual(Fraction(result.recent_atr_bps.numerator,result.recent_atr_bps.denominator),
                                 Fraction(width*10000,CLOSE))

    def test_zero_reference_is_unknown_not_infinite_ratio(self):
        m=MarketConditions()
        now=fill_bars(m,recent=200,reference=0)
        result=m.observe(now)
        self.assertEqual(result.volatility_band,"unknown")
        self.assertIsNone(result.volatility_ratio)
        self.assertIn("zero_volatility_reference",result.data_issues)

    def test_gap_resets_warmup_does_not_include_missing_interval(self):
        m=MarketConditions()
        fill_bars(m)
        m.update_bar(bar(82))
        r=m.observe(bar(82).available_ms)
        self.assertEqual(r.completed_true_ranges,0)
        self.assertEqual(r.volatility_band,"unknown")

    def test_completed_bar_and_delayed_availability(self):
        with self.assertRaises(ValueError):
            bar(0,delay=-1)
        m=MarketConditions()
        now=fill_bars(m)
        m.update_bar(bar(81,delay=P+1))
        r=m.observe(bar(81,delay=P+1).available_ms)
        self.assertEqual(r.bar_availability_delay_ms,P+1)
        self.assertIn("stale_completed_bar",r.data_issues)
        self.assertEqual(r.volatility_band,"unknown")

    def test_duplicate_reversed_and_invalid_ohlc_bar_rejected(self):
        m=MarketConditions()
        m.update_bar(bar(1))
        with self.assertRaises(ValueError):
            m.update_bar(bar(1))
        with self.assertRaises(ValueError):
            m.update_bar(bar(0))
        with self.assertRaises(ValueError):
            ClosedMidBar(T0,T0+P,100,99,98,100,1)

    def test_true_range_includes_prior_close_on_contiguous_bar(self):
        m=MarketConditions()
        for i in range(80):
            m.update_bar(bar(i))
        start=T0+80*P
        m.update_bar(ClosedMidBar(start,start+P,CLOSE+400,CLOSE+451,CLOSE+350,CLOSE+400,3))
        r=m.observe(start+P)
        self.assertEqual(r.recent_atr_points,Ratio(19*200+451,40))


class QuoteTests(unittest.TestCase):
    def test_prior_reference_excludes_current_expanded_spread(self):
        m=MarketConditions()
        now=fill_quotes(m,T0)
        m.update_quote(quote(now,spread=4))
        r=m.observe(now)
        self.assertEqual(r.prior_spread_samples,21)
        self.assertEqual(r.prior_spread_median_points,2)
        self.assertEqual(r.spread_ratio,Ratio(4,2))
        self.assertIn("spread_expansion",r.stress_flags)

    def test_spread_absolute_boundary_and_zero_reference(self):
        m=MarketConditions()
        now=fill_quotes(m,T0,spread=0)
        m.update_quote(quote(now,spread=30))
        r=m.observe(now)
        self.assertIn("zero_spread_reference",r.data_issues)
        self.assertNotIn("wide_spread",r.stress_flags)
        m.update_quote(quote(now+100,spread=31))
        self.assertIn("wide_spread",m.observe(now+100).stress_flags)

    def test_old_side_detected_even_with_fresh_receipt(self):
        m=MarketConditions()
        m.update_quote(quote(T0+3000,bid_age=2001))
        r=m.observe(T0+3000)
        self.assertEqual(r.quote_age_ms,2001)
        self.assertEqual(r.receipt_age_ms,0)
        self.assertIn("stale_quote_side",r.data_issues)
        self.assertNotIn("stale_quote_receipt",r.data_issues)

    def test_stale_receipt_detected_without_new_ticks(self):
        m=MarketConditions()
        m.update_quote(quote(T0))
        self.assertNotIn("stale_quote_receipt",m.observe(T0+2000).data_issues)
        self.assertIn("stale_quote_receipt",m.observe(T0+2001).data_issues)

    def test_future_side_crossed_and_reversed_quotes_rejected(self):
        for args in ((T0,T0+1,T0,100,102),(T0,T0,T0,102,100)):
            with self.assertRaises(ValueError):
                TimedQuote(*args)
        m=MarketConditions()
        m.update_quote(quote(T0+100))
        for q in (quote(T0+100),quote(T0),quote(T0+101,bid_age=2)):
            with self.assertRaises(ValueError):
                m.update_quote(q)

    def test_receipt_gap_resets_spread_reference_and_suppresses_jump_ratio(self):
        m=MarketConditions()
        next_stamp=fill_quotes(m,T0)
        m.update_quote(quote(next_stamp+5000,mid_move=1000))
        r=m.observe(next_stamp+5000)
        self.assertIn("receipt_gap",r.stress_flags)
        self.assertIn("spread_reference_warmup",r.data_issues)
        self.assertEqual(r.prior_spread_samples,0)
        self.assertIsNone(r.midpoint_jump_x2)
        self.assertIsNone(r.jump_reference_atr_ratio)

    def test_stale_side_resets_spread_reference(self):
        m=MarketConditions()
        now=fill_quotes(m,T0)
        # One side remains unchanged at its prior timestamp, then a new
        # receipt arrives after that side exceeds the age bound.
        later=now+2000
        m.update_quote(quote(later,bid_age=2100))
        self.assertEqual(m.observe(later).prior_spread_samples,0)
        m.update_quote(quote(later+100))
        self.assertIn("spread_reference_warmup",m.observe(later+100).data_issues)

    def test_heartbeat_cannot_pad_reference_samples(self):
        m=MarketConditions()
        m.update_quote(quote(T0))
        with self.assertRaises(ValueError):
            m.update_quote(TimedQuote(T0+100,T0,T0,110000,110002))
        m.update_quote(quote(T0+100))
        self.assertEqual(m.observe(T0+100).prior_spread_samples,1)

    def test_expired_previous_quote_breaks_reference_without_observation(self):
        m=MarketConditions()
        now=fill_quotes(m,T0)
        m.update_quote(quote(now+2000))
        r=m.observe(now+2000)
        self.assertEqual(r.prior_spread_samples,0)
        self.assertIsNone(r.midpoint_jump_x2)
        self.assertNotIn("receipt_gap",r.stress_flags)
        self.assertEqual(r.status,"unverified")

    def test_stale_spread_does_not_create_current_stress_signal(self):
        m=MarketConditions()
        now=fill_quotes(m,T0)
        m.update_quote(quote(now,spread=40))
        self.assertIn("spread_expansion",m.observe(now).stress_flags)
        r=m.observe(now+2001)
        self.assertEqual(r.spread_points,40)
        self.assertNotIn("wide_spread",r.stress_flags)
        self.assertNotIn("spread_expansion",r.stress_flags)
        self.assertEqual(r.status,"unverified")

    def test_same_side_timestamp_cannot_claim_different_price(self):
        m=MarketConditions()
        m.update_quote(quote(T0))
        with self.assertRaises(ValueError):
            m.update_quote(TimedQuote(T0+100,T0,T0+100,110001,110003))


class CombinedConditionTests(unittest.TestCase):
    def test_complete_normal_sample_is_observation_not_permission(self):
        m=MarketConditions()
        now=fill_quotes(m,fill_bars(m))
        m.update_quote(quote(now))
        r=m.observe(now)
        self.assertEqual(r.status,"observations_ready")
        self.assertEqual(r.volatility_band,"normal")
        self.assertFalse(r.trading_authorized)
        self.assertEqual(r.policy_sha256,POLICY_SHA256)

    def test_large_contiguous_midpoint_jump_uses_reference_atr_x2(self):
        m=MarketConditions()
        now=fill_quotes(m,fill_bars(m))
        m.update_quote(quote(now,mid_move=100))
        r=m.observe(now)
        self.assertEqual(r.midpoint_jump_x2,200)
        self.assertEqual(Fraction(r.jump_reference_atr_ratio.numerator,r.jump_reference_atr_ratio.denominator),1)
        self.assertIn("large_midpoint_jump",r.stress_flags)
        self.assertEqual(r.status,"stress_proxy")

    def test_high_volatility_not_automatically_stress_and_extreme_flagged(self):
        for width,status in ((300,"observations_ready"),(600,"stress_proxy")):
            m=MarketConditions()
            now=fill_quotes(m,fill_bars(m,recent=width))
            m.update_quote(quote(now))
            self.assertEqual(m.observe(now).status,status)

    def test_no_observation_from_future_or_reversed_clock(self):
        m=MarketConditions()
        m.update_quote(quote(T0+100))
        with self.assertRaises(ValueError):
            m.observe(T0)
        r=m.observe(T0+200)
        with self.assertRaises(ValueError):
            m.update_quote(quote(T0+150))
        self.assertEqual(m.observe(T0+200),r)

    def test_future_suffix_does_not_mutate_previous_result(self):
        m=MarketConditions()
        now=fill_quotes(m,fill_bars(m))
        m.update_quote(quote(now))
        first=m.observe(now)
        m.update_quote(quote(now+100,spread=50))
        self.assertEqual(first.spread_points,2)
        self.assertFalse(first.stress_flags)
        self.assertIn("wide_spread",m.observe(now+100).stress_flags)
        with self.assertRaises(FrozenInstanceError):
            first.status="clear"

    def test_reserved_or_invalid_times_fail_before_state_mutation(self):
        m=MarketConditions()
        for value in (START_MS-1,END_MS,True):
            with self.assertRaises(ValueError):
                m.observe(value)
        self.assertEqual(m.observe(T0).status,"unverified")
        self.assertFalse(m.observe(T0).trading_authorized)
