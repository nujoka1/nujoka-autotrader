import hmac
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from autotrader.pullback_execution import CompletedTrade
from autotrader.pullback_loss import LossGatedPullbackExecutionCase
from autotrader.pullback_loss_journal import Checkpoint, LossJournal, ResetPermit, _permit_message
from autotrader.pullback_news import NewsGatedPullbackExecutionCase
from autotrader.sizing import decimal_exact, exact
from test_pullback_execution import COSTS, PRIMARY, TIMING, account, entered, side_quote
from test_pullback_news import FORM, CONFIRM, form, confirm, timeline
from test_pullback_confirmation import quote

KEY=b"explicit synthetic verifier key only!!"
BASE=FORM-600_000


def scope(costs=COSTS):
    return NewsGatedPullbackExecutionCase(PRIMARY,costs,TIMING,timeline()).report().policy_sha256


def journal(path, *, mode="two_loss_latch", costs=COSTS, now=BASE, checkpoint=None):
    return LossJournal(path,journal_id="fixture-run",scope_sha256=scope(costs),mode=mode,
                       reset_key=KEY,now_ms=now,recover=checkpoint is not None,
                       expected_checkpoint=checkpoint)


def sample(offset, *, costs=COSTS, result="loss"):
    _,p,_=entered(costs=costs)
    setup=replace(p.setup,**{k:v+offset for k,v in vars(p.setup).items() if k.endswith("_ms")})
    p=replace(p,setup=setup,entry_ms=p.entry_ms+offset,
              account=replace(p.account,available_ms=p.account.available_ms+offset))
    units=exact(p.units)
    fee=units*F(costs.commission_points,100000)+exact(costs.fixed_commission_usd)
    financing=units*F(costs.financing_debit_points,100000)+exact(costs.fixed_financing_usd)
    fill=p.stop_points-3 if result=="loss" else p.target_points
    if result=="flat":
        points=(fee+financing)*100000/units
        assert points.denominator==1
        fill=p.entry_points+int(points)
    gross=units*F(fill-p.entry_points,100000)
    reason={"loss":"stop","win":"target","flat":"time"}[result]
    return CompletedTrade(p,p.entry_ms+200,fill,reason,decimal_exact(gross),
                          decimal_exact(fee),decimal_exact(financing),
                          decimal_exact(gross-fee-financing))


def seed(j,case_id,offset,*,costs=COSTS,result="loss"):
    tr=sample(offset,costs=costs,result=result)
    j.reserve(case_id,tr.position,costs)
    j.record_close(case_id,tr,available_ms=tr.exit_ms)
    return tr


def permit(j,action,now,**kw):
    s=j.snapshot()
    p=ResetPermit(s.journal_id,s.checkpoint.sequence,s.checkpoint.head_sha256,
                  action,"approval-"+str(s.checkpoint.sequence),"reviewer",now,now,
                  0,0,0,True,"a"*64,"0"*64)
    p=replace(p,**kw)
    return replace(p,signature=hmac.new(KEY,_permit_message(p),sha256).hexdigest())


def integrated(j,case_id="case",cal=None):
    cal=timeline() if cal is None else cal
    e=LossGatedPullbackExecutionCase(PRIMARY,COSTS,TIMING,cal,journal=j,case_id=case_id)
    # Reuse only the existing fixture stream construction, not its engine.
    with patch("test_pullback_news.NewsGatedPullbackExecutionCase",return_value=e):
        _,r,b,peak=form(cal)
    r,bar=confirm(e,b,peak)
    return e,r,bar


class FixtureCase(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"pullback-loss-fixture"

    def open(self,**kw):
        j=journal(self.path,**kw)
        self.addCleanup(j.close)
        return j



class LossJournalTests(FixtureCase):
    def test_two_losses_latch_and_exact_duplicate_is_idempotent(self):
        j=self.open()
        a=seed(j,"a",-240_000)
        b=seed(j,"b",-120_000)
        s=j.snapshot()
        self.assertEqual((s.consecutive_losses,s.closed_count,s.loss_latched),(2,2,True))
        self.assertEqual(j.record_close("a",a,available_ms=b.exit_ms),s.checkpoint)
        self.assertEqual(j.snapshot(),s)
        self.assertEqual(j.entry_blocker("c",FORM),"consecutive_loss_latch")
        with self.assertRaises(ValueError):
            j.reserve("c",sample(0).position,COSTS)

    def test_count_only_and_win_reset_flat_preserves_streak(self):
        costs=replace(COSTS,fixed_commission_usd=D(0),fixed_financing_usd=D(0))
        j=self.open(mode="count_only",costs=costs)
        seed(j,"a",-300_000,costs=costs)
        tr=seed(j,"flat",-240_000,costs=costs,result="flat")
        self.assertEqual(tr.net_usd,0)
        self.assertEqual(j.snapshot().consecutive_losses,1)
        seed(j,"b",-180_000,costs=costs)
        self.assertEqual(j.snapshot().consecutive_losses,2)
        self.assertFalse(j.snapshot().loss_latched)
        seed(j,"win",-120_000,costs=costs,result="win")
        self.assertEqual(j.snapshot().consecutive_losses,0)
        self.assertIsNone(j.entry_blocker("fresh",FORM))
        self.assertEqual(j.entry_blocker("a",FORM),"duplicate_case")

    def test_conflicting_close_and_invalid_net_hold_unresolved(self):
        j=self.open()
        tr=sample(-120_000)
        j.reserve("a",tr.position,COSTS)
        with self.assertRaises(ValueError):
            j.record_close("a",replace(tr,net_usd=tr.net_usd+D(1)),available_ms=tr.exit_ms)
        s=j.snapshot()
        self.assertTrue(s.restart_hold)
        self.assertEqual((s.active_case_id,s.closed_count),("a",0))
        with self.assertRaises(ValueError):
            j.apply_permit(permit(j,"resume",tr.exit_ms),now_ms=tr.exit_ms)
        j.record_close("a",tr,available_ms=tr.exit_ms)
        self.assertIsNone(j.snapshot().active_case_id)
        self.assertTrue(j.snapshot().restart_hold)
        with self.assertRaises(ValueError):
            j.record_close("a",replace(tr,exit_points=tr.exit_points+1),available_ms=tr.exit_ms)
        self.assertEqual(j.snapshot().closed_count,1)

    def test_restart_requires_external_head_and_separate_authorizations(self):
        j=self.open()
        seed(j,"a",-240_000)
        seed(j,"b",-120_000)
        head=j.snapshot().checkpoint
        j.close()
        with self.assertRaises(ValueError):
            journal(self.path,checkpoint=Checkpoint(head.sequence,"f"*64),now=FORM)
        j=self.open(checkpoint=head,now=FORM)
        self.assertTrue(j.snapshot().restart_hold and j.snapshot().loss_latched)
        p=permit(j,"resume",FORM)
        j.apply_permit(p,now_ms=FORM)
        self.assertFalse(j.snapshot().restart_hold)
        self.assertTrue(j.snapshot().loss_latched)
        with self.assertRaises(ValueError):
            j.apply_permit(p,now_ms=FORM)
        j.apply_permit(permit(j,"reset_loss",FORM),now_ms=FORM)
        self.assertEqual(j.snapshot().consecutive_losses,0)
        self.assertFalse(j.snapshot().loss_latched)
        self.assertFalse(j.snapshot().trading_authorized)

    def test_reset_loss_cannot_clear_restart_and_nonflat_stale_invalid_signature_rejected(self):
        j=self.open()
        seed(j,"a",-240_000)
        seed(j,"b",-120_000)
        head=j.snapshot().checkpoint
        j.close()
        j=self.open(checkpoint=head,now=FORM)
        bad=[permit(j,"reset_loss",FORM,long_units=1),
             permit(j,"reset_loss",FORM,complete=False),
             permit(j,"reset_loss",FORM,pending_orders=1),
             permit(j,"reset_loss",FORM,checkpoint_sha256="f"*64),
             replace(permit(j,"reset_loss",FORM),signature="f"*64)]
        s=j.snapshot()
        for p in bad:
            with self.subTest(p=p),self.assertRaises(ValueError):
                j.apply_permit(p,now_ms=FORM)
            self.assertEqual(j.snapshot(),s)
        with self.assertRaises(ValueError):
            j.apply_permit(permit(j,"reset_loss",FORM),now_ms=FORM+2001)
        j.apply_permit(permit(j,"reset_loss",FORM),now_ms=FORM)
        self.assertTrue(j.snapshot().restart_hold)
        self.assertFalse(j.snapshot().loss_latched)

    def test_owner_lock_partial_record_and_tamper_fail_closed(self):
        j=self.open()
        head=j.snapshot().checkpoint
        with self.assertRaises(OSError):
            journal(self.path,checkpoint=head,now=FORM)
        # A new unexpected record cannot be silently ignored on reserve.
        (self.path/"00000002.json").write_bytes(b"{")
        with self.assertRaises(ValueError):
            j.reserve("a",sample(0).position,COSTS)
        with self.assertRaises(ValueError):
            j.snapshot()
        j.close()
        with self.assertRaises(ValueError):
            journal(self.path,checkpoint=head,now=FORM)

    def test_recovery_does_not_accept_missing_or_wrong_typed_checkpoint(self):
        j=self.open()
        head=j.snapshot().checkpoint
        j.close()
        for checkpoint in (None,Checkpoint(True,head.head_sha256),Checkpoint(1,"bad")):
            with self.assertRaises(ValueError):
                LossJournal(self.path,journal_id="fixture-run",scope_sha256=scope(),
                            mode="two_loss_latch",reset_key=KEY,now_ms=FORM,
                            recover=True,expected_checkpoint=checkpoint)
        self.assertTrue(self.open(checkpoint=head,now=FORM).snapshot().restart_hold)

    def test_forged_chain_and_wrong_scope_rejected(self):
        j=self.open()
        head=j.snapshot().checkpoint
        j.close()
        with self.assertRaises(ValueError):
            journal(self.path,mode="count_only",checkpoint=head,now=FORM)
        p=self.path/"00000001.json"
        p.write_bytes(p.read_bytes().replace(b"fixture-run",b"fixture-alt"))
        with self.assertRaises(ValueError):
            journal(self.path,checkpoint=head,now=FORM)


class IntegratedLossTests(FixtureCase):
    # Inherit only the setup/open helpers, not journal scenarios.
    def test_durable_reservation_and_actual_stop_close(self):
        j=self.open()
        e,r,b=integrated(j)
        self.assertEqual(r.status,"entry_pending")
        r=e.update_quote(quote(CONFIRM+100,b.close_x2),account=account(CONFIRM+100))
        self.assertEqual(r.status,"open")
        self.assertEqual(j.snapshot().active_case_id,"case")
        p=r.position
        e.update_quote(side_quote(p.entry_ms+100,p.stop_points,1))
        r=e.update_quote(side_quote(p.entry_ms+200,p.stop_points-3,1))
        self.assertEqual((r.status,r.reason),("closed","stop"))
        self.assertLess(r.trade.net_usd,0)
        self.assertEqual(j.snapshot().consecutive_losses,1)
        self.assertIsNone(j.snapshot().active_case_id)
        self.assertFalse(r.loss_journal_fault)
        self.assertFalse(r.trading_authorized)

    def test_formation_latched_while_count_control_retains_independent_risk(self):
        j=self.open()
        seed(j,"a",-240_000)
        seed(j,"b",-120_000)
        e,r,b=integrated(j)
        self.assertEqual(r.reason,"loss_consecutive_loss_latch")
        self.assertIsNone(r.position)

    def test_count_control_still_rejects_small_account(self):
        j=self.open(mode="count_only")
        seed(j,"a",-240_000)
        seed(j,"b",-120_000)
        e,r,b=integrated(j)
        self.assertEqual(r.status,"entry_pending")
        r=e.update_quote(quote(CONFIRM+100,b.close_x2),account=account(CONFIRM+100,D(100)))
        self.assertEqual(r.reason,"minimum_exceeds_budget")
        self.assertEqual(j.snapshot().closed_count,2)
        self.assertIsNone(j.snapshot().active_case_id)

    def test_journal_unavailable_does_not_prevent_protective_exit_and_reconcile(self):
        j=self.open()
        e,r,b=integrated(j)
        r=e.update_quote(quote(CONFIRM+100,b.close_x2),account=account(CONFIRM+100))
        self.assertEqual(r.status,"open")
        p=r.position
        head=j.snapshot().checkpoint
        j.close()
        e.update_quote(side_quote(p.entry_ms+100,p.stop_points,1))
        r=e.update_quote(side_quote(p.entry_ms+200,p.stop_points-3,1))
        self.assertEqual((r.status,r.reason),("closed","stop"))
        self.assertTrue(r.loss_journal_fault)
        self.assertIsNone(r.loss_snapshot)
        now=r.trade.exit_ms+100
        j=self.open(checkpoint=head,now=now)
        self.assertEqual(j.snapshot().active_case_id,"case")
        with self.assertRaises(ValueError):
            j.apply_permit(permit(j,"resume",now),now_ms=now)
        j.record_close("case",r.trade,available_ms=now)
        self.assertTrue(j.snapshot().restart_hold)
        j.apply_permit(permit(j,"resume",now),now_ms=now)
        self.assertEqual(j.snapshot().consecutive_losses,1)

    def test_directory_sync_failure_denies_fill(self):
        j=self.open()
        e,r,b=integrated(j)
        head=j.snapshot().checkpoint
        with patch.object(LossJournal,"_sync_dir",side_effect=OSError("fixture fault")):
            r=e.update_quote(quote(CONFIRM+100,b.close_x2),account=account(CONFIRM+100))
        self.assertEqual(r.reason,"loss_journal_reservation_failed")
        self.assertIsNone(r.position)
        self.assertTrue(r.loss_journal_fault)
        j.close()
        with self.assertRaises(ValueError):
            journal(self.path,checkpoint=head,now=CONFIRM+200)

    def test_scope_mismatch_and_news_still_blocks(self):
        j=self.open()
        with self.assertRaises(ValueError):
            LossGatedPullbackExecutionCase(PRIMARY,replace(COSTS,stop_gap_points=21),
                                            TIMING,timeline(),journal=j,case_id="case")
        e,r,b=integrated(j,cal=timeline(FORM))
        self.assertEqual(r.reason,"news_formation_blocked")
        self.assertIsNone(j.snapshot().active_case_id)
