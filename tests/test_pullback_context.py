import tempfile
import unittest
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from autotrader.cross_market_context import (
    BAR_MS, INSTRUMENTS, MAX_PUBLICATION_DELAY_MS, POLICY_SHA256,
    ContextBar, ContextTracker,
)
from autotrader.market_conditions import TimedQuote
from autotrader.momentum_pullback import START_MS, END_MS, CompletedMid
from autotrader.pullback_context import ContextGatedPullbackExecutionCase
from autotrader.pullback_context_research import (
    prepare_registration,run_registered,generate_context,_paired,
)
from autotrader.pullback_loss_journal import LossJournal
from autotrader.pullback_research import _account
from autotrader.pullback_research_protocol import PRIMARY,KEY,SCENES,SCENARIOS,identity
from autotrader.pullback_research_tapes import generate

CLOSE=(START_MS+10*24*60*60*1000)//BAR_MS*BAR_MS


def bar(i,close,*,delta=0,delay=1000,complete=True):
    instrument=INSTRUMENTS[i]
    return ContextBar(instrument.symbol,close,close+delay,200_000+delta,
                      instrument.points_per_price,complete)


def feed(tracker,rows):
    for b in sorted(rows,key=lambda x:(x.available_ms,x.symbol)):
        if not tracker.ingest(b):
            raise AssertionError(tracker.fault)


def pair(votes,*,close=CLOSE,delay=1000):
    return tuple(bar(i,close-BAR_MS) for i in range(5))+tuple(
        bar(i,close,delta=10*votes[i]*INSTRUMENTS[i].eurusd_orientation,delay=delay)
        for i in range(5))


class ContextContractTests(unittest.TestCase):
    def test_fixed_instrument_and_policy_identity(self):
        self.assertEqual(POLICY_SHA256,"07c16ba9260a7d8179a7c5b084dba84e9681efdf762d3441c7753067f9ddca04")
        self.assertEqual([i.symbol for i in INSTRUMENTS],
                         ["GBPUSD","AUDUSD","USDJPY","USDCHF","USDCAD"])
        self.assertNotIn("XAUUSD",[i.symbol for i in INSTRUMENTS])

    def test_long_short_orientation_and_exact_normalization(self):
        for side in (1,-1):
            with self.subTest(side=side):
                t=ContextTracker()
                feed(t,pair([side]*3+[-side,0]))
                a=t.assess(CLOSE+1000,side)
                self.assertEqual((a.status,a.aligned,a.opposite,a.neutral),("aligned",3,1,1))
                for e in a.evidence[:3]:
                    self.assertEqual(Fraction(e.normalized_return),Fraction(side,20_000))
                    self.assertEqual(e.vote,side)
                    self.assertEqual(len(e.latest_sha256),64)
                    self.assertEqual(e.latest_close_ms,CLOSE)
                    self.assertEqual(e.latest_available_ms,CLOSE+1000)
                    self.assertEqual(e.previous_available_ms,CLOSE-BAR_MS+1000)
                self.assertFalse(a.trading_authorized)

    def test_two_positive_votes_neutral_not_majority(self):
        t=ContextTracker()
        feed(t,pair([1,1,-1,0,0]))
        a=t.assess(CLOSE+1000,1)
        self.assertEqual((a.status,a.aligned,a.neutral),("not_aligned",2,2))

    def test_missing_symbol_and_noncontiguous_buckets_cannot_pass(self):
        t=ContextTracker()
        rows=pair([1]*5)
        feed(t,[b for b in rows if b.symbol!="USDCAD"])
        a=t.assess(CLOSE+1000,1)
        self.assertEqual((a.status,a.aligned),("unverified",0))
        self.assertEqual(a.evidence[-1].reason,"missing_symbol")
        t=ContextTracker()
        rows=[replace(b,close_ms=b.close_ms-BAR_MS,available_ms=b.available_ms-BAR_MS)
              if b.symbol=="GBPUSD" and b.close_ms==CLOSE-BAR_MS else b
              for b in rows]
        feed(t,rows)
        self.assertEqual(t.assess(CLOSE+1000,1).evidence[0].reason,"noncontiguous_buckets")

    def test_stale_bars_at_exact_new_clock_bucket_and_recovery(self):
        t=ContextTracker()
        feed(t,pair([1]*5,delay=0))
        self.assertEqual(t.assess(CLOSE+BAR_MS-1,1).status,"aligned")
        a=t.assess(CLOSE+BAR_MS,1)
        self.assertEqual(a.status,"unverified")
        self.assertTrue(all(e.reason=="stale_or_unsynchronized_bucket" for e in a.evidence))
        feed(t,[bar(i,CLOSE+BAR_MS,delta=20*INSTRUMENTS[i].eurusd_orientation)
                for i in range(5)])
        self.assertEqual(t.assess(CLOSE+BAR_MS+1000,1).status,"aligned")

    def test_publication_delay_exact_boundary_and_incomplete_bar(self):
        for delay,status in ((MAX_PUBLICATION_DELAY_MS,"aligned"),
                             (MAX_PUBLICATION_DELAY_MS+1,"unverified")):
            t=ContextTracker()
            feed(t,pair([1]*5,delay=delay))
            a=t.assess(CLOSE+delay,1)
            self.assertEqual(a.status,status)
            if status=="unverified":
                self.assertTrue(all(e.reason=="late_publication" for e in a.evidence))
        t=ContextTracker()
        rows=list(pair([1]*5))
        rows[-1]=replace(rows[-1],complete=False)
        feed(t,rows)
        self.assertEqual(t.assess(CLOSE+1000,1).evidence[-1].reason,"incomplete_bucket")

    def test_future_receipt_retroactive_decision_and_duplicate_revision_latch_fault(self):
        t=ContextTracker()
        feed(t,pair([1]*5))
        self.assertEqual(t.assess(CLOSE+999,1).reason,"availability_regression")
        self.assertEqual(t.assess(CLOSE+1001,1).status,"unverified")
        t=ContextTracker()
        rows=pair([1]*5)
        feed(t,rows)
        self.assertFalse(t.ingest(replace(rows[-1],close_x2=200_123)))
        self.assertEqual(t.assess(CLOSE+1000,1).reason,"duplicate_revised_or_reversed_bucket")
        self.assertFalse(t.ingest(bar(0,CLOSE+BAR_MS)))

    def test_unavailable_future_symbol_not_backfilled_and_invalid_boundary_rejected(self):
        t=ContextTracker()
        rows=pair([1]*5)
        feed(t,[b for b in rows if not (b.symbol=="GBPUSD" and b.close_ms==CLOSE)])
        first=t.assess(CLOSE+1000,1)
        self.assertEqual(first.status,"unverified")
        self.assertFalse(t.ingest(replace(rows[5],available_ms=CLOSE+999)))
        self.assertEqual(t.assess(CLOSE+2000,1).reason,"availability_regression")
        for change in ({"symbol":"EURUSD"},{"symbol":"XAUUSD"},{"points_per_price":1000},
                       {"available_ms":CLOSE-1},{"close_ms":END_MS},
                       {"close_ms":START_MS},{"close_ms":CLOSE+1},
                       {"close_x2":True},{"source":"real_provider"},{"complete":1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(bar(0,CLOSE),**change)


class ContextExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.scene,self.scenario=SCENES[0],SCENARIOS[0]
        self.tape=generate(self.scene,self.scenario)
        self.pattern,self.events=generate_context(self.scene,self.tape)
        from autotrader.pullback_news import NewsGatedPullbackExecutionCase as NewsCase
        scope=NewsCase(PRIMARY,self.scenario.costs,self.scenario.timing,self.tape.timeline).report().policy_sha256
        self.journal=LossJournal(Path(self.temp.name)/"pullback-loss-fixture",
                journal_id="context-test",scope_sha256=scope,mode="count_only",
                reset_key=KEY,now_ms=self.tape.events[0].available_ms)
        self.addCleanup(self.journal.close)
        self.case=ContextGatedPullbackExecutionCase(PRIMARY,self.scenario.costs,self.scenario.timing,
                                      self.tape.timeline,journal=self.journal,case_id="case")
        self.index=self.cursor=0

    def drive_to(self,status):
        while self.cursor<len(self.tape.events):
            e=self.tape.events[self.cursor]
            self.cursor+=1
            while self.index<len(self.events) and self.events[self.index].available_ms<=e.available_ms:
                self.case.update_context(self.events[self.index])
                self.index+=1
            if type(e) is CompletedMid:
                r=self.case.update_m1(e,asof_ms=e.available_ms)
            elif type(e) is TimedQuote:
                r=self.case.update_quote(e,account=_account(e.available_ms))
            if (status(r) if callable(status) else r.status==status):
                return r
        self.fail("desired status not reached: "+status)

    def test_context_fault_between_formation_and_confirmation_is_terminal(self):
        self.drive_to(lambda r:r.formation_context is not None)
        self.assertFalse(self.case.update_context(self.events[-1]))
        r=self.drive_to("entry_rejected")
        self.assertEqual(r.reason,"context_confirmation_unverified")
        self.assertEqual(r.formation_context.assessment.status,"aligned")
        self.assertEqual(r.confirmation_context.assessment.status,"unverified")
        self.assertIsNone(self.journal.snapshot().active_case_id)

    def test_fault_during_pending_blocks_reservation(self):
        r=self.drive_to("entry_pending")
        self.assertEqual(r.formation_context.assessment.status,"aligned")
        self.assertEqual(r.confirmation_context.assessment.status,"aligned")
        self.assertFalse(self.case.update_context(self.events[-1]))
        r=self.drive_to("entry_rejected")
        self.assertEqual(r.reason,"context_pending_unverified")
        self.assertIsNone(r.position)
        self.assertIsNone(self.journal.snapshot().active_case_id)

    def test_invalid_context_after_entry_does_not_prevent_protective_exit(self):
        r=self.drive_to("open")
        self.assertEqual(r.latest_pending_context.assessment.status,"aligned")
        checks=r.pending_context_checks
        self.assertFalse(self.case.update_context(None))
        with patch.object(ContextTracker,"assess",side_effect=AssertionError("exit called context gate")):
            r=self.drive_to("closed")
        self.assertEqual(r.reason,"stop")
        self.assertIsNotNone(r.trade)
        self.assertEqual(r.pending_context_checks,checks)
        self.assertIsNone(self.journal.snapshot().active_case_id)

    def test_context_assessment_failure_abstains_without_reservation(self):
        with patch.object(ContextTracker,"assess",side_effect=RuntimeError("fixture fault")):
            r=self.drive_to("entry_rejected")
        self.assertEqual(r.reason,"context_formation_unverified")
        self.assertEqual(r.formation_context.assessment.reason,"context_assessment_failed")
        self.assertIsNone(self.journal.snapshot().active_case_id)


class MatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registration=prepare_registration()
        cls.report=run_registered(cls.registration["registration_sha256"])

    def test_registration_and_complete_paired_fixed_matrix(self):
        self.assertEqual(self.report["registration_sha256"],identity(self.report["manifest"]))
        self.assertEqual(self.report["manifest"]["case_budget"],60)
        self.assertEqual(len(self.report["manifest"]["context_tapes"]),30)
        self.assertTrue(self.report["comparison_complete"])
        self.assertFalse(self.report["research_accepted"])
        self.assertFalse(self.report["trading_authorized"])
        self.assertIsNone(self.report["selected_candidate"])
        self.assertEqual(identity({k:v for k,v in self.report.items() if k!="report_sha256"}),
                         self.report["report_sha256"])
        with patch("autotrader.pullback_context_research.replay_control") as replay:
            with self.assertRaisesRegex(ValueError,"registration mismatch"):
                run_registered("0"*64)
            replay.assert_not_called()

    def test_identical_tape_pairs_deltas_and_negative_results_retained(self):
        for scenario in self.report["results"]:
            a,b=(scenario["arms"][name] for name in ("no_context","context_majority"))
            self.assertEqual(len(a["cases"]),10)
            self.assertEqual(len(b["cases"]),10)
            for first,second in zip(a["cases"],b["cases"],strict=True):
                self.assertEqual(first["scene_id"],second["scene_id"])
                self.assertEqual(first["tape_sha256"],second["tape_sha256"])
                self.assertEqual(first["context_tape_sha256"],second["context_tape_sha256"])
            delta=Fraction(b["overall"]["realized_net_usd"])-Fraction(a["overall"]["realized_net_usd"])
            self.assertEqual(Fraction(scenario["paired_net_delta_usd"]),delta)
            self.assertEqual(Fraction(scenario["mean_delta_per_opportunity_usd"]),delta/10)
            self.assertLess(delta,0)  # deliberately scripted counterexample, not an empirical conclusion
            self.assertTrue(scenario["complete"])

    def test_gate_rejections_late_data_news_and_causal_evidence(self):
        rows={r["scene_id"]:r for r in self.report["results"][0]["arms"]["context_majority"]["cases"]}
        self.assertEqual(rows["2017-01-17"]["reason"],"context_formation_not_aligned")
        self.assertEqual(rows["2019-01-15"]["reason"],"context_formation_unverified")
        self.assertEqual(rows["2021-01-19"]["reason"],"context_formation_unverified")
        late=rows["2024-01-16"]
        self.assertEqual(late["reason"],"context_formation_unverified")
        self.assertEqual(late["consumed_context_bars"],9)
        self.assertEqual(rows["2020-01-14"]["reason"],"news_formation_blocked")
        self.assertEqual(rows["2023-01-17"]["reason"],"news_formation_unverified")
        self.assertIsNone(rows["2020-01-14"]["context_receipts"]["formation"])
        mixed=rows["2022-01-18"]["context_receipts"]["formation"]["assessment"]
        self.assertEqual((mixed["side"],mixed["aligned"],mixed["opposite"]),(-1,3,2))
        for row in rows.values():
            for receipt in row["context_receipts"].values():
                if receipt:
                    for e in receipt["assessment"]["evidence"]:
                        if e["latest_available_ms"] is not None:
                            self.assertLessEqual(e["latest_available_ms"],receipt["asof_ms"])

    def test_pair_mismatch_and_unresolved_outcome_cannot_be_cash_zero(self):
        a=self.report["results"][0]["arms"]["no_context"]["cases"][0]
        b=self.report["results"][0]["arms"]["context_majority"]["cases"][0]
        with self.assertRaises(ValueError):
            _paired([a],[{**b,"context_tape_sha256":"0"*64}])
        with self.assertRaises(ValueError):
            _paired([a,a],[b,b])
        p=_paired([a],[{**b,"status":"unresolved_exposure","trade":None}])[0]
        self.assertFalse(p["complete"])
        self.assertIsNone(p["net_delta_usd"])
