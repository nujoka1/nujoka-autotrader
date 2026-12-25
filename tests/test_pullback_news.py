import unittest
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from unittest.mock import patch

from autotrader.calendar_qualification import (
    COVERAGE, PROTOCOL, SourceReview, canonical,
)
from autotrader.calendar_replay import CalendarTimeline, ReviewedVersion, EPOCH
from autotrader.momentum_pullback import MINUTE_MS, END_MS
from autotrader.pullback_news import NewsGatedPullbackExecutionCase
from autotrader.pullback_execution import Timing, EXIT_MODES
from autotrader.tick_execution import EntryObservation
from test_pullback_execution import (
    PRIMARY, COSTS, TIMING, account, ready, side_quote,
)
from test_pullback_confirmation import MID, ms, m1, reflect, quote

START = ms("2018-01-16",13)
FORM = START+31*MINUTE_MS
CONFIRM = FORM+MINUTE_MS
WINDOW = 30*MINUTE_MS


def stamp(ms_value):
    return EPOCH+timedelta(milliseconds=ms_value)


def utc(ms_value):
    return stamp(ms_value).isoformat(timespec="seconds").replace("+00:00","Z")


def version(source, available=FORM-5*MINUTE_MS, event=None, *, bad=False,
            coverage_end=FORM+2*60*MINUTE_MS):
    events=[] if event is None else [{
        "event_id":"usd-cpi:synthetic","family":"usd-cpi","currency":"USD",
        "wall_time":stamp(event).replace(tzinfo=None).isoformat(timespec="seconds"),
        "source_timezone":"UTC","scheduled_utc":utc(event),
    }]
    payload={"protocol":PROTOCOL,"source_id":"fixture-"+source,
             "available_utc":utc(available),
             "coverage_start_utc":utc(FORM-2*60*MINUTE_MS),
             "coverage_end_utc":utc(coverage_end),
             "covered_families":list(COVERAGE),"events":events}
    body=canonical(payload)
    def digest(s):
        return sha256((source+str(available)+s).encode()).hexdigest()
    review=SourceReview("fixture-"+source,"publisher-"+source,"lineage-"+source,
                        sha256(body).hexdigest(),digest("original"),digest("availability"),
                        digest("rights"),digest("receipt"),"reviewer",stamp(available),True,True)
    return ReviewedVersion(body+b"!" if bad else body,review)


def timeline(event=None):
    return CalendarTimeline((version("a",event=event),),(version("b",event=event),))


def form(calendar, *, side=1, timing=TIMING, candidate=PRIMARY):
    e=NewsGatedPullbackExecutionCase(candidate,COSTS,timing,calendar)
    for i in range(81*15):
        b=m1(START-(81*15-i)*MINUTE_MS,MID-100,MID+100,MID)
        e.update_m1(b,asof_ms=b.available_ms)
    bars=[m1(START+i*MINUTE_MS,MID-10,MID+10) for i in range(15)]
    for i in range(15):
        center=MID+20*i
        half=40 if i>=12 else 12
        bars.append(m1(START+(15+i)*MINUTE_MS,center-half,center+half))
    peak=bars[-1].high_x2
    bars.append(m1(START+30*MINUTE_MS,peak-70,peak-10))
    if side==-1:
        bars=list(map(reflect,bars))
    for b in bars[:-1]:
        e.update_m1(b,asof_ms=b.available_ms)
    bar=bars[-1]
    for i in range(22):
        e.update_quote(quote(FORM-(21-i)*50,bar.close_x2))
    r=e.update_m1(bar,asof_ms=FORM)
    return e,r,bar,peak


def confirm(e,bar,peak,side=1):
    trigger=peak-6
    b=m1(FORM,trigger-66,trigger+14,trigger,count=12)
    if side==-1:
        b=reflect(b)
    for t in range(FORM+1000,CONFIRM,1000):
        e.update_quote(quote(t,bar.close_x2))
    e.update_quote(quote(CONFIRM,b.close_x2))
    return e.update_m1(b,asof_ms=CONFIRM),b


def pending(calendar, *, side=1, timing=TIMING, candidate=PRIMARY):
    e,r,bar,peak=form(calendar,side=side,timing=timing,candidate=candidate)
    r,b=confirm(e,bar,peak,side)
    return e,r,b


class PullbackNewsTests(unittest.TestCase):
    def test_clear_checks_all_stages_and_matches_ungated_execution(self):
        cal=timeline()
        e,r,b=pending(cal)
        self.assertEqual(r.status,"entry_pending")
        self.assertTrue(r.formation_news.clear and r.confirmation_news.clear)
        self.assertEqual(r.formation_news.asof_ms,FORM)
        self.assertEqual(r.confirmation_news.asof_ms,CONFIRM)
        for receipt in (r.formation_news,r.confirmation_news):
            self.assertEqual(receipt.observation.selected_artifact_sha256s,
                             (cal.first[0].review.normalized_sha256,cal.second[0].review.normalized_sha256))
        now=CONFIRM+100
        r=e.update_quote(quote(now,b.close_x2),account=account(now))
        self.assertEqual(r.status,"open")
        self.assertTrue(r.latest_pending_news.clear)
        self.assertEqual(r.latest_pending_news.asof_ms,now)
        self.assertEqual(r.pending_news_checks,1)
        self.assertTrue(r.news_checked)
        self.assertFalse(r.trading_authorized)
        self.assertFalse(r.research_accepted)
        base,baseline,baseline_bar=ready()
        base_report=base.update_quote(quote(now,baseline_bar.close_x2),account=account(now))
        self.assertEqual(r.position,base_report.position)
        self.assertNotEqual(r.policy_sha256,base_report.policy_sha256)

    def test_formation_blocks_at_both_inclusive_exact_boundaries(self):
        for side in (1,-1):
            for event in (FORM-WINDOW,FORM+WINDOW):
                with self.subTest(side=side,event=event):
                    e,r,bar,peak=form(timeline(event),side=side)
                    self.assertEqual((r.status,r.reason),
                                     ("entry_rejected","news_formation_blocked"))
                    self.assertEqual(r.formation_news.observation.event_ids,
                                     ("usd-cpi:synthetic",))
                    later,b=confirm(e,bar,peak,side)
                    self.assertEqual(later,r)
                    self.assertIsNone(later.confirmation_news)
                    self.assertIsNone(later.position)

    def test_just_outside_window_is_clear_at_formation(self):
        for event in (FORM-WINDOW-1000,FORM+WINDOW+1000):
            e,r,bar,peak=form(timeline(event))
            self.assertEqual(r.status,"observing")
            self.assertTrue(r.formation_news.clear)

    def test_confirmation_boundary_blocks_previously_clear_formation(self):
        e,r,b=pending(timeline(CONFIRM+WINDOW))
        self.assertTrue(r.formation_news.clear)
        self.assertEqual(r.reason,"news_confirmation_blocked")
        self.assertEqual(r.confirmation_news.observation.status,"blocked")
        self.assertIsNone(r.position)
        now=CONFIRM+100
        self.assertEqual(e.update_quote(quote(now,b.close_x2),account=account(now)),r)

    def test_missing_and_future_reviews_cannot_resurrect_formation(self):
        cases=(CalendarTimeline((),()),CalendarTimeline((version("a"),),()),
               CalendarTimeline((version("a",FORM+1000),),(version("b",FORM+1000),)))
        for cal in cases:
            e,r,bar,peak=form(cal)
            self.assertEqual(r.reason,"news_formation_unverified")
            self.assertEqual(r.formation_news.observation.reason,"missing_asof_review")
            later,b=confirm(e,bar,peak)
            self.assertEqual(later,r)

    def test_conflicting_sources_fail_closed(self):
        cal=CalendarTimeline((version("a",event=FORM),),(version("b",event=FORM+1000),))
        _,r,_,_=form(cal)
        self.assertEqual(r.reason,"news_formation_unverified")
        self.assertEqual(r.formation_news.observation.reason,"calendar_disagreement")

    def test_stale_incomplete_shared_lineage_and_hash_mismatch_block(self):
        a,b=version("a"),version("b")
        cases=(
            CalendarTimeline((version("a",FORM-25*60*MINUTE_MS),),(b,)),
            CalendarTimeline((version("a",coverage_end=FORM+WINDOW-1000),),(b,)),
            CalendarTimeline((a,),(replace(b,review=replace(b.review,lineage_id=a.review.lineage_id)),)),
            CalendarTimeline((version("a",bad=True),),(b,)),
            CalendarTimeline((replace(a,review=replace(a.review,rights_approved=False)),),(b,)),
        )
        for cal in cases:
            _,r,_,_=form(cal)
            self.assertEqual(r.reason,"news_formation_unverified")
            self.assertFalse(r.formation_news.clear)

    def test_future_bad_version_selected_at_confirmation_not_formation(self):
        a0,b0=version("a"),version("b")
        a1=version("a",CONFIRM,bad=True)
        cal=CalendarTimeline((a0,a1),(b0,))
        e,r,b=pending(cal)
        self.assertTrue(r.formation_news.clear)
        self.assertEqual(r.formation_news.observation.selected_artifact_sha256s[0],
                         a0.review.normalized_sha256)
        self.assertEqual(r.reason,"news_confirmation_unverified")
        self.assertEqual(r.confirmation_news.observation.selected_artifact_sha256s[0],
                         a1.review.normalized_sha256)
        self.assertEqual(r.confirmation_news.observation.reason,"calendar_qualification_failed")

    def test_valid_revised_schedule_is_used_at_confirmation(self):
        a0,b0=version("a"),version("b")
        a1,b1=(version(source,CONFIRM,event=CONFIRM+MINUTE_MS)
               for source in ("a","b"))
        cal=CalendarTimeline((a0,a1),(b0,b1))
        _,r,_=pending(cal)
        self.assertTrue(r.formation_news.clear)
        self.assertEqual(r.reason,"news_confirmation_blocked")
        self.assertEqual(r.confirmation_news.observation.selected_artifact_sha256s,
                         (a1.review.normalized_sha256,b1.review.normalized_sha256))

    def test_pending_exact_boundary_before_latency_is_terminal(self):
        cal=timeline(CONFIRM+WINDOW+1000)
        e,r,b=pending(cal,timing=Timing(1500,100,5000))
        self.assertEqual(r.status,"entry_pending")
        now=CONFIRM+999
        r=e.update_quote(quote(now,b.close_x2))
        self.assertEqual(r.status,"entry_pending")
        self.assertTrue(r.latest_pending_news.clear)
        now=CONFIRM+1000
        r=e.update_quote(quote(now,b.close_x2))
        self.assertEqual(r.reason,"news_pending_blocked")
        self.assertEqual(r.latest_pending_news.asof_ms,now)
        self.assertEqual(r.pending_news_checks,2)
        now=CONFIRM+1500
        self.assertEqual(e.update_quote(quote(now,b.close_x2),account=account(now)),r)

    def test_pending_clock_advance_rechecks_schedule_without_quote(self):
        e,r,b=pending(timeline(CONFIRM+WINDOW+1000),timing=Timing(1500,100,5000))
        r=e.advance(CONFIRM+1000)
        self.assertEqual(r.reason,"news_pending_blocked")
        self.assertIsNone(r.position)

    def test_pending_bad_revision_no_fallback_even_on_wide_spread(self):
        a0,b0=version("a"),version("b")
        a1,b1=version("a",CONFIRM+1000,bad=True),version("b",CONFIRM+1000)
        cal=CalendarTimeline((a0,a1),(b0,b1))
        e,r,b=pending(cal,timing=Timing(1500,100,5000))
        now=CONFIRM+1000
        r=e.update_quote(quote(now,b.close_x2,spread=41))
        self.assertEqual(r.reason,"news_pending_unverified")
        self.assertEqual(r.latest_pending_news.observation.selected_artifact_sha256s,
                         (a1.review.normalized_sha256,b1.review.normalized_sha256))

    def test_stop_and_target_during_news_do_not_call_calendar(self):
        for side in (1,-1):
            for reason in ("stop","target"):
                cal=timeline(CONFIRM+WINDOW+1000)
                e,r,b=pending(cal,side=side)
                now=CONFIRM+100
                r=e.update_quote(quote(now,b.close_x2),account=account(now))
                p=r.position
                self.assertIsNotNone(p)
                self.assertEqual(cal.assess(CONFIRM+1000).status,"blocked")
                mark=p.stop_points if reason=="stop" else p.target_points
                with patch.object(CalendarTimeline,"assess",side_effect=AssertionError("exit consulted calendar")):
                    pending_exit=e.update_quote(side_quote(CONFIRM+1000,mark,side))
                    self.assertEqual(pending_exit.exit_request.reason,reason)
                    closed=e.update_quote(side_quote(CONFIRM+1100,mark,side,spread=41))
                    self.assertEqual(closed.trade.reason,reason)
                    self.assertEqual(e.advance(CONFIRM+1200),closed)
                self.assertEqual(closed.pending_news_checks,r.pending_news_checks)

    def test_time_exit_during_bad_calendar_never_consults_timeline(self):
        a,b=version("a"),version("b")
        cal=CalendarTimeline((a,version("a",CONFIRM+1000,bad=True)),(b,))
        e,r,bar=pending(cal)
        now=CONFIRM+100
        r=e.update_quote(quote(now,bar.close_x2),account=account(now))
        p=r.position
        self.assertIsNotNone(p)
        with patch.object(CalendarTimeline,"assess",side_effect=AssertionError("exit consulted calendar")):
            t=p.entry_ms+30*MINUTE_MS
            r=e.advance(t)
            self.assertEqual(r.reason,"time")
            r=e.update_quote(side_quote(t+100,p.entry_points,1))
            self.assertEqual(r.trade.reason,"time")

    def test_m5_momentum_exit_and_bar_processing_do_not_consult_news(self):
        cal=timeline(CONFIRM+WINDOW+1000)
        candidate=replace(PRIMARY,exit_mode=EXIT_MODES[1])
        e,r,b=pending(cal,candidate=candidate)
        now=CONFIRM+100
        r=e.update_quote(quote(now,b.close_x2),account=account(now))
        p=r.position
        self.assertIsNotNone(p)
        checks=r.pending_news_checks
        start=b.close_ms
        mid=b.close_x2
        with patch.object(CalendarTimeline,"assess",side_effect=AssertionError("open trade consulted calendar")):
            for i in range(15):
                candle=m1(start+i*MINUTE_MS,mid-4,mid+4,mid)
                for t in range(now+1000,candle.close_ms,1000):
                    e.update_quote(quote(t,mid))
                e.update_quote(quote(candle.close_ms,mid))
                now=candle.close_ms
                r=e.update_m1(candle,asof_ms=now)
                if r.status=="exit_pending":
                    break
            self.assertEqual(r.reason,"m5_momentum_loss")
            r=e.update_quote(quote(now+100,mid))
            self.assertEqual(r.trade.reason,"m5_momentum_loss")
            self.assertEqual(r.pending_news_checks,checks)

    def test_malformed_clear_receipt_and_exception_fail_closed(self):
        for observer in (EntryObservation("clear","bad_clear"),None,ValueError("bad artifact")):
            kwargs=({"side_effect":observer} if isinstance(observer,Exception)
                    else {"return_value":observer})
            with patch.object(CalendarTimeline,"assess",**kwargs):
                _,r,_,_=form(timeline())
            self.assertEqual(r.reason,"news_formation_unverified")
            self.assertFalse(r.formation_news.clear)

    def test_requires_typed_timeline_and_rejects_reserved_clock(self):
        with self.assertRaises(ValueError):
            NewsGatedPullbackExecutionCase(PRIMARY,COSTS,TIMING,None)
        e,r,b=pending(timeline())
        with patch.object(CalendarTimeline,"assess",side_effect=AssertionError("reserved clock read")):
            with self.assertRaises(ValueError):
                e.advance(END_MS)
        self.assertEqual(e.report(),r)

    def test_cancellation_after_clear_formation_is_terminal(self):
        e,r,bar,peak=form(timeline())
        self.assertTrue(r.formation_news.clear)
        now=FORM+50
        r=e.update_quote(quote(now,r.formation_setup.invalidation_mid_x2))
        self.assertEqual(r.reason,"selected_setup_cancelled")
        self.assertIsNone(r.confirmation_news)


if __name__ == "__main__":
    unittest.main()
