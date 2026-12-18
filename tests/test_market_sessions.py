"""Clock/attribution fixtures, not historical trading results."""
import unittest
from dataclasses import FrozenInstanceError
from datetime import date,datetime,timedelta,timezone
from unittest.mock import patch

from autotrader.market_sessions import SessionClock,attribute_fixture,EPOCH,ZONE_KEYS,_load_rules
from autotrader.tick_execution import Intent,Trade

UTC=timezone.utc


def t(day,hh,mm=0,ss=0):
    return datetime.fromisoformat(day).replace(hour=hh,minute=mm,second=ss,tzinfo=UTC)


def ms(value):
    return (value-EPOCH)//timedelta(milliseconds=1)


class SessionClockTests(unittest.TestCase):
    def setUp(self):
        self.clock=SessionClock()

    def test_london_winter_and_summer_local_open(self):
        for day,open_hour in (("2018-01-15",8),("2018-07-16",7)):
            with self.subTest(day=day):
                before=t(day,open_hour)-timedelta(milliseconds=1)
                self.assertNotIn("london",self.clock.classify(before).clock_sessions)
                self.assertIn("london",self.clock.classify(t(day,open_hour)).clock_sessions)

    def test_new_york_winter_and_summer_local_open(self):
        for day,open_hour in (("2018-01-15",13),("2018-07-16",12)):
            with self.subTest(day=day):
                self.assertNotIn("new_york",self.clock.classify(t(day,open_hour)-timedelta(milliseconds=1)).clock_sessions)
                self.assertIn("new_york",self.clock.classify(t(day,open_hour)).clock_sessions)

    def test_us_europe_dst_mismatch_not_fixed_utc_overlap(self):
        # March 19 2018 US DST but UK still on winter time.
        label=self.clock.classify(t("2018-03-19",12))
        self.assertEqual(label.bucket,"london+new_york")
        local=dict(label.local_times)
        self.assertTrue(local["london"].endswith("+00:00"))
        self.assertTrue(local["new_york"].endswith("-04:00"))

    def test_sydney_seasonal_open_and_tokyo_no_dst_fixture(self):
        for day,sydney_hour in (("2018-01-15",21),("2018-07-16",22)):
            label=self.clock.classify(t(day,sydney_hour))
            self.assertIn("sydney",label.clock_sessions)
            self.assertNotIn("sydney",self.clock.classify(t(day,sydney_hour)-timedelta(milliseconds=1)).clock_sessions)
            self.assertIn("tokyo",self.clock.classify(t(day,0)).clock_sessions)
            self.assertNotIn("tokyo",self.clock.classify(t(day,9)).clock_sessions)

    def test_london_close_is_exclusive(self):
        for day,close_hour in (("2018-01-15",17),("2018-07-16",16)):
            self.assertIn("london",self.clock.classify(t(day,close_hour)-timedelta(milliseconds=1)).clock_sessions)
            self.assertNotIn("london",self.clock.classify(t(day,close_hour)).clock_sessions)

    def test_weekend_and_week_open_close_proxies(self):
        # Friday/Sunday 17:00 New York in January = 22:00 UTC.
        friday_before=self.clock.classify(t("2018-01-12",21,45))
        self.assertTrue(friday_before.weekly_transition_proxy)
        self.assertFalse(friday_before.weekend_proxy)
        self.assertEqual(friday_before.bucket,"weekly_transition_proxy")
        closed=self.clock.classify(t("2018-01-12",22))
        self.assertTrue(closed.weekend_proxy)
        self.assertEqual(closed.bucket,"weekend_proxy")
        self.assertTrue(self.clock.classify(t("2018-01-13",12)).weekend_proxy)
        self.assertTrue(self.clock.classify(t("2018-01-14",21,59)).weekend_proxy)
        opened=self.clock.classify(t("2018-01-14",22))
        self.assertFalse(opened.weekend_proxy)
        self.assertTrue(opened.weekly_transition_proxy)
        self.assertFalse(self.clock.classify(t("2018-01-14",22,15)).weekly_transition_proxy)

    def test_weekend_proxy_shifts_in_new_york_summer(self):
        self.assertFalse(self.clock.classify(t("2018-07-13",20,59)).weekend_proxy)
        self.assertTrue(self.clock.classify(t("2018-07-13",21)).weekend_proxy)
        self.assertFalse(self.clock.classify(t("2018-07-15",21)).weekend_proxy)

    def test_daily_rollover_buffer_half_open_and_seasonal(self):
        for day,hour in (("2018-01-15",22),("2018-07-16",21)):
            boundary=t(day,hour)
            self.assertFalse(self.clock.classify(boundary-timedelta(minutes=15,milliseconds=1)).daily_rollover_proxy)
            self.assertEqual(self.clock.classify(boundary-timedelta(minutes=15)).bucket,"daily_rollover_proxy")
            self.assertTrue(self.clock.classify(boundary).daily_rollover_proxy)
            self.assertFalse(self.clock.classify(boundary+timedelta(minutes=15)).daily_rollover_proxy)

    def test_raw_membership_retained_when_proxy_overrides_bucket(self):
        label=self.clock.classify(t("2018-01-15",22))
        self.assertEqual(label.bucket,"daily_rollover_proxy")
        self.assertIn("sydney",label.clock_sessions)
        self.assertFalse(label.trading_authorized)
        self.assertEqual(len(label.local_times),4)

    def test_off_session_label_does_not_claim_market_closed(self):
        label=self.clock.classify(t("2018-07-16",21,30))
        self.assertEqual(label.bucket,"off_session_proxy")
        self.assertEqual(label.clock_sessions,())
        self.assertFalse(label.weekend_proxy)
        self.assertFalse(label.trading_authorized)

    def test_dst_repeated_local_hour_is_unambiguous_from_utc(self):
        a=self.clock.classify(t("2018-11-04",5,30))
        b=self.clock.classify(t("2018-11-04",6,30))
        self.assertNotEqual(dict(a.local_times)["new_york"],dict(b.local_times)["new_york"])
        self.assertTrue(a.weekend_proxy and b.weekend_proxy)

    def test_policy_fingerprints_bind_exact_timezone_rules(self):
        second=SessionClock()
        self.assertEqual(self.clock.policy_sha256,second.policy_sha256)
        self.assertEqual(set(self.clock.rule_sha256),ZONE_KEYS)
        self.assertTrue(all(len(digest)==64 for digest in self.clock.rule_sha256.values()))

    def test_policy_is_immutable_and_rule_fingerprint_changes_identity(self):
        with self.assertRaises(FrozenInstanceError):
            self.clock.policy_sha256="unreviewed"
        with self.assertRaises(TypeError):
            self.clock.rule_sha256["Asia/Tokyo"]="unreviewed"
        def different(key):
            zone,digest=_load_rules(key)
            return zone,("0"*64 if key=="Asia/Tokyo" else digest)
        with patch("autotrader.market_sessions._load_rules",side_effect=different):
            alternate=SessionClock()
        self.assertNotEqual(alternate.policy_sha256,self.clock.policy_sha256)

    def test_missing_timezone_rules_fails_closed(self):
        with patch("autotrader.market_sessions.zoneinfo.TZPATH",()),patch(
                "autotrader.market_sessions.files",side_effect=ModuleNotFoundError("fixture")):
            with self.assertRaises(ValueError):
                SessionClock()

    def test_reserved_naive_non_utc_and_noninteger_rejected(self):
        for value in (datetime(2025,1,1,tzinfo=UTC),datetime(2018,1,1),
                      datetime(2018,1,1,tzinfo=timezone(timedelta(hours=1)))):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.clock.classify(value)
        for value in (True,-1,10**30):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.clock.classify_ms(value)


class SessionAttributionTests(unittest.TestCase):
    def setUp(self):
        self.clock=SessionClock()
        self.start=date(2018,1,1)
        self.end=date(2018,2,1)
        self.a=ms(t("2018-01-15",8,30))
        self.b=ms(t("2018-01-15",14))

    def report(self,intents,trades):
        return attribute_fixture(intents,trades,start=self.start,end=self.end,clock=self.clock)

    def test_overlaps_count_once_and_totals_reconcile(self):
        intents=[Intent(self.a,1,10,20),Intent(self.b,1,10,20)]
        trades=[Trade(self.a+100,self.a+200,1,1000,1012,"target",12,9),
                Trade(self.b+100,self.b+200,1,1000,990,"stop",-10,-13)]
        r=self.report(intents,trades)
        self.assertEqual(r["totals"]["signals"],2)
        self.assertEqual(r["totals"]["closed_trades"],2)
        self.assertEqual(r["totals"]["net_points"],-4)
        self.assertEqual(r["totals"]["mean_net_points_ratio"],{"numerator":-4,"denominator":2})
        self.assertEqual(r["buckets"]["tokyo+london"]["closed_trades"],1)
        self.assertEqual(r["buckets"]["london+new_york"]["closed_trades"],1)
        self.assertFalse(r["research_accepted"])
        self.assertFalse(r["trading_authorized"])

    def test_signal_and_fill_clock_categories_are_separate(self):
        before=ms(t("2018-01-15",13))-1
        fill=before+1
        r=self.report([Intent(before,1,10,20)],
                      [Trade(fill,fill+100,1,1000,1020,"target",20,17)])
        self.assertEqual(r["buckets"]["london"]["signals"],1)
        self.assertEqual(r["buckets"]["london"]["closed_trades"],0)
        self.assertIsNone(r["buckets"]["london"]["mean_net_points_ratio"])
        self.assertEqual(r["buckets"]["london+new_york"]["closed_trades"],1)

    def test_empty_cash_control_keeps_expectancy_undefined(self):
        r=self.report([],[])
        self.assertEqual(r["buckets"],{})
        self.assertEqual(r["totals"]["closed_trades"],0)
        self.assertIsNone(r["totals"]["mean_net_points_ratio"])

    def test_bad_chronology_duplicate_signals_or_trade_pnl_rejected(self):
        with self.assertRaises(ValueError):
            self.report([Intent(self.a,1,10,20)]*2,[])
        with self.assertRaises(ValueError):
            self.report([],[Trade(self.a,self.a+100,1,1000,1020,"target",99,12)])
        with self.assertRaises(ValueError):
            self.report([],[Trade(self.a,self.a+100,1,1000,1020,"target",20,21)])
        with self.assertRaises(ValueError):
            self.report([],[Trade(self.a,self.a+100,1,1000,1020,"target",20,17),
                            Trade(self.a+50,self.a+200,1,1000,1020,"target",20,17)])

    def test_reserved_range_rejected_before_iteration(self):
        def forbidden():
            raise AssertionError("must reject before iteration")
            yield
        with self.assertRaises(ValueError):
            attribute_fixture(forbidden(),forbidden(),start=date(2024,12,1),end=date(2025,2,1),clock=self.clock)

    def test_out_of_window_trade_rejected(self):
        outside=ms(t("2018-02-01",0))
        with self.assertRaises(ValueError):
            self.report([],[Trade(outside,outside+100,1,1000,1020,"target",20,17)])
