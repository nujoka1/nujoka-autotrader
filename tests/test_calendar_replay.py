"""Synthetic calendar/tick fixtures only: no external or restricted data."""
from dataclasses import replace
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
import unittest
from unittest.mock import patch

from autotrader.calendar_qualification import COVERAGE,PROTOCOL,SourceReview,canonical,assess_reviewed_news
from autotrader.calendar_replay import CalendarTimeline,ReviewedVersion,replay_fixture,policy_identity,EPOCH
from autotrader.tick_execution import Costs,Intent,Tick,EntryObservation,replay,replay_many

BASE=datetime(2018,1,12,13,0,tzinfo=timezone.utc)
T0=(BASE-EPOCH)//timedelta(milliseconds=1)
START=date(2018,1,1)
END=date(2018,2,1)
COSTS=Costs(latency_ms=100,slippage_points=2,commission_points=3,
            max_spread_points=10,entry_expiry_ms=5000)


def stamp(t):
    return t.isoformat(timespec="seconds").replace("+00:00","Z")


def version(source,available=None,event=None,*,bad=False):
    available=BASE-timedelta(minutes=5) if available is None else available
    events=[] if event is None else [{"event_id":"usd-cpi:fixture","family":"usd-cpi","currency":"USD",
            "wall_time":event.replace(tzinfo=None).isoformat(timespec="seconds"),
            "source_timezone":"UTC","scheduled_utc":stamp(event)}]
    payload={"protocol":PROTOCOL,"source_id":"fixture-"+source,"available_utc":stamp(available),
             "coverage_start_utc":stamp(BASE-timedelta(hours=1)),
             "coverage_end_utc":stamp(BASE+timedelta(hours=2)),
             "covered_families":list(COVERAGE),"events":events}
    artifact=canonical(payload)
    key=source+stamp(available)
    d=lambda suffix:sha256((key+suffix).encode()).hexdigest()
    review=SourceReview("fixture-"+source,"publisher-"+source,"lineage-"+source,
                        sha256(artifact).hexdigest(),d("original"),d("availability"),
                        d("rights"),d("receipt"),"reviewer",available,True,True)
    return ReviewedVersion(artifact+b"!" if bad else artifact,review)


def timeline(event=None):
    return CalendarTimeline((version("a",event=event),),(version("b",event=event),))


def run(ticks,intents,calendar):
    return replay_fixture(ticks,intents,calendar,start=START,end=END,costs=COSTS)


class CalendarTimelineTests(unittest.TestCase):
    def test_missing_calendar_at_signal_time_abstains(self):
        result=CalendarTimeline((),()).assess(T0)
        self.assertEqual((result.status,result.reason),("unverified","missing_asof_review"))

    def test_exact_asof_selection_never_parses_future_version(self):
        a0,b0=version("a"),version("b")
        a1=version("a",BASE+timedelta(seconds=1),bad=True)
        t=CalendarTimeline((a0,a1),(b0,))
        with patch("autotrader.calendar_replay.assess_reviewed_news",wraps=assess_reviewed_news) as assess:
            early=t.assess(T0)
            self.assertEqual(early.status,"clear")
            self.assertEqual(assess.call_args.args[1],a0.artifact)
            late=t.assess(T0+1000)
            self.assertEqual(late.status,"unverified")
            self.assertEqual(assess.call_args.args[1],a1.artifact)
        self.assertEqual(late.selected_artifact_sha256s,(a1.review.normalized_sha256,b0.review.normalized_sha256))

    def test_versions_after_decision_cannot_clear_missing_calendar(self):
        future=BASE+timedelta(seconds=1)
        t=CalendarTimeline((version("a",future),),(version("b",future),))
        self.assertEqual(t.assess(T0).status,"unverified")
        self.assertEqual(t.assess(T0+1000).status,"clear")

    def test_reject_duplicate_availability_and_changed_source_stream(self):
        with self.assertRaises(ValueError):
            CalendarTimeline((version("a"),version("a")),())
        with self.assertRaises(ValueError):
            CalendarTimeline((version("a"),version("b",BASE)),())

    def test_reject_restricted_and_subsecond_availability_metadata(self):
        a=version("a")
        for time in (datetime(2025,1,1,tzinfo=timezone.utc),BASE+timedelta(microseconds=1)):
            with self.subTest(time=time),self.assertRaises(ValueError):
                CalendarTimeline((replace(a,review=replace(a.review,verified_available_utc=time)),),())

    def test_invalid_clock_rejected_without_qualifier(self):
        t=timeline()
        with patch("autotrader.calendar_replay.assess_reviewed_news",side_effect=AssertionError("unexpected assessment")):
            for now in (-1,True,10**30):
                self.assertEqual(t.assess(now).status,"unverified")


class CalendarReplayTests(unittest.TestCase):
    def test_signal_rejected_at_inclusive_boundary_and_never_requeued(self):
        # Release is exactly 30m behind the signal, but clear by the next tick.
        event=BASE-timedelta(minutes=30)
        r=run([Tick(T0+100,1000,1002),Tick(T0+200,1000,1002)],
              [Intent(T0,1,10,20)],timeline(event))["result"]
        self.assertEqual(r["entry_gate"]["rejected_signals"],1)
        self.assertFalse(r["open_position"])
        self.assertFalse(r["pending_entry"])
        record=r["entry_gate"]["records"][0]
        self.assertEqual((record["action"],record["observed_ms"],record["status"]),
                         ("signal_rejected",T0,"blocked"))
        self.assertEqual(record["event_ids"],("usd-cpi:fixture",))

    def test_pending_entry_cancelled_on_first_news_boundary_before_fill(self):
        # Initially clear; first fill-eligible quote coincides with the window.
        event=BASE+timedelta(minutes=30,seconds=1)
        r=run([Tick(T0,1000,1002),Tick(T0+1000,1000,1002)],
              [Intent(T0,1,10,20)],timeline(event))["result"]
        self.assertEqual(r["entry_gate"]["cancelled_entries"],1)
        self.assertFalse(r["open_position"])
        self.assertFalse(r["pending_entry"])
        self.assertEqual([x["action"] for x in r["entry_gate"]["records"]],
                         ["signal_admitted","pending_cancelled"])

    def test_bad_new_snapshot_cancels_pending_even_when_spread_prevents_fill(self):
        newer=BASE+timedelta(seconds=1)
        t=CalendarTimeline((version("a"),version("a",newer,bad=True)),
                           (version("b"),version("b",newer)))
        r=run([Tick(T0,1000,1002),Tick(T0+1000,1000,1050),Tick(T0+1100,1000,1002)],
              [Intent(T0,1,10,20)],t)["result"]
        self.assertEqual(r["entry_gate"]["cancelled_entries"],1)
        self.assertEqual(r["entry_gate"]["records"][-1]["status"],"unverified")
        self.assertFalse(r["open_position"])

    def test_stop_and_target_exits_identical_to_baseline_during_news(self):
        event=BASE+timedelta(minutes=30,seconds=1)
        for quote,reason in ((990,"stop"),(1030,"target")):
            with self.subTest(reason=reason):
                ticks=[Tick(T0+100,1000,1002),Tick(T0+1000,quote,quote+2),
                       Tick(T0+1100,quote,quote+2)]
                intents=[Intent(T0,1,10,20)]
                baseline=replay(ticks,intents,COSTS)
                result=run(ticks,intents,timeline(event))["result"]
                self.assertEqual(result["trades"],baseline["trades"])
                self.assertEqual(result["trades"][0].reason,reason)
                self.assertEqual(result["entry_gate"]["admitted_entries"],1)
                self.assertEqual([r["action"] for r in result["entry_gate"]["records"]],
                                 ["signal_admitted","entry_admitted"])

    def test_short_stop_while_calendar_becomes_unverified(self):
        t=CalendarTimeline((version("a"),version("a",BASE+timedelta(seconds=1),bad=True)),
                           (version("b"),))
        ticks=[Tick(T0+100,1000,1002),Tick(T0+1000,1020,1022),Tick(T0+1100,1020,1022)]
        intents=[Intent(T0,-1,10,20)]
        r=run(ticks,intents,t)["result"]
        self.assertEqual(r["trades"],replay(ticks,intents,COSTS)["trades"])
        self.assertEqual(r["trades"][0].reason,"stop")

    def test_exit_does_not_invoke_entry_gate_at_all(self):
        calls=[]
        t=timeline()
        def gate(_timeline,ms):
            calls.append(ms)
            if ms>=T0+1000:
                raise AssertionError("exit attempted to consult the entry gate")
            return EntryObservation("clear","synthetic_permission")
        ticks=[Tick(T0+100,1000,1002),Tick(T0+1000,990,992),Tick(T0+1100,980,982)]
        with patch.object(CalendarTimeline,"assess",autospec=True,side_effect=gate):
            r=run(ticks,[Intent(T0,1,10,20)],t)["result"]
        self.assertEqual(calls,[T0,T0+100])
        self.assertEqual(r["trades"][0].reason,"stop")

    def test_clear_fixture_matches_all_baseline_fields(self):
        ticks=[Tick(T0+100,1000,1002),Tick(T0+200,990,992),Tick(T0+300,980,982)]
        intents=[Intent(T0,1,10,20)]
        report=run(ticks,intents,timeline())
        result=dict(report["result"])
        gate=result.pop("entry_gate")
        self.assertEqual(result,replay(ticks,intents,COSTS))
        self.assertEqual(gate["admitted_entries"],1)
        self.assertEqual(report["policy_sha256"],policy_identity())
        self.assertTrue(report["synthetic_only"])
        self.assertFalse(report["research_accepted"])
        self.assertFalse(report["trading_authorized"])

    def test_conflicting_or_missing_calendar_never_fills(self):
        for t in (CalendarTimeline((),()),
                  CalendarTimeline((version("a"),),(version("b",event=BASE),))):
            with self.subTest(timeline=t):
                r=run([Tick(T0+100,1000,1002)],[Intent(T0,1,10,20)],t)["result"]
                self.assertEqual(r["entry_gate"]["rejected_signals"],1)
                self.assertFalse(r["open_position"])

    def test_expiry_and_future_signals_keep_baseline_semantics(self):
        ticks=[Tick(T0+100,1000,1050),Tick(T0+5001,1000,1002)]
        intents=[Intent(T0,1,10,20),Intent(T0+6000,1,10,20)]
        r=run(ticks,intents,timeline())["result"]
        self.assertEqual(r["expired_entries"],1)
        self.assertEqual(r["future_signals"],1)

    def test_outside_development_range_rejected_before_iteration(self):
        def forbidden():
            raise AssertionError("fixture iteration before range admission")
            yield
        with self.assertRaises(ValueError):
            replay_fixture(forbidden(),forbidden(),timeline(),start=date(2024,12,1),end=date(2025,2,1))

    def test_mixed_entry_checks_rejected_before_ticks(self):
        with self.assertRaises(ValueError):
            replay_many([],{"a":([],COSTS),"b":([],COSTS)},entry_checks={"a":timeline().assess})

    def test_malformed_gate_result_aborts_experiment(self):
        with self.assertRaises(ValueError):
            replay_many([Tick(T0+100,1000,1002)],{"x":([Intent(T0,1,10,20)],COSTS)},
                        entry_checks={"x":lambda _:True})

    def test_malformed_entry_observation_rejected(self):
        with self.assertRaises(ValueError):
            EntryObservation("clear","bad reason")
