import unittest
from dataclasses import replace
from decimal import Decimal as D, localcontext
from fractions import Fraction as F

from autotrader.momentum_pullback import MINUTE_MS, END_MS
from autotrader.market_conditions import TimedQuote
from autotrader.pullback_execution import (
    AccountFixture, Candidate, Timing, PullbackExecutionCase, EXIT_MODES, HOLD_MS,
)
from autotrader.stressed_sizing import CostEnvelope
from test_pullback_confirmation import MID, ms, m1, reflect, quote


COSTS = CostEnvelope(2,3,8,2,4,5,20,D(".10"),D(".05"))
TIMING = Timing(100,100,5000)
PRIMARY = Candidate("london_or_ny_normal_high","close_break",EXIT_MODES[0])


def account(now, equity=D(10000)):
    return AccountFixture(equity,equity,equity,equity,D(1000),D(1000),D(10000),
                          D(1),now,True,True,False,True)


def ready(*, side=1, candidate=PRIMARY, costs=COSTS, timing=TIMING):
    e=PullbackExecutionCase(candidate,costs,timing)
    start=ms("2018-01-16",13)
    for i in range(81*15):
        b=m1(start-(81*15-i)*MINUTE_MS,MID-100,MID+100,MID)
        e.update_m1(b,asof_ms=b.available_ms)
    bars=[m1(start+i*MINUTE_MS,MID-10,MID+10) for i in range(15)]
    for i in range(15):
        center=MID+20*i
        half=40 if i>=12 else 12
        bars.append(m1(start+(15+i)*MINUTE_MS,center-half,center+half))
    peak=bars[-1].high_x2
    bars.append(m1(start+30*MINUTE_MS,peak-70,peak-10))
    if side==-1:
        bars=list(map(reflect,bars))
    for b in bars[:-1]:
        e.update_m1(b,asof_ms=b.available_ms)
    formation=bars[-1]
    now=formation.close_ms
    for i in range(22):
        e.update_quote(quote(now-(21-i)*50,formation.close_x2))
    e.update_m1(formation,asof_ms=now)
    trigger=peak-6
    b=m1(now,trigger-66,trigger+14,trigger,count=12)
    if side==-1:
        b=reflect(b)
    for t in range(now+1000,b.close_ms,1000):
        e.update_quote(quote(t,formation.close_x2))
    e.update_quote(quote(b.close_ms,b.close_x2))
    r=e.update_m1(b,asof_ms=b.close_ms)
    return e,r,b


def entered(**kwargs):
    e,r,b=ready(**kwargs)
    assert r.status=="entry_pending",r
    now=b.close_ms+100
    q=quote(now,b.close_x2)
    r=e.update_quote(q,account=account(now))
    assert r.status=="open",r
    return e,r.position,b


def side_quote(now,mark,side,spread=3):
    bid=mark if side==1 else mark-spread
    return TimedQuote(now,now,now,bid,bid+spread)


class ExecutionTests(unittest.TestCase):
    def test_long_short_fill_side_and_absolute_stop_exact_sizing(self):
        for side in (1,-1):
            e,p,b=entered(side=side)
            q=quote(p.entry_ms,b.close_x2)
            self.assertEqual(p.entry_points,(q.ask_points if side==1 else q.bid_points)+side*2)
            x2=p.setup.invalidation_mid_x2
            self.assertEqual(p.stop_points,x2//2 if side==1 else -(-x2//2))
            self.assertEqual(p.target_points,p.entry_points+2*(p.entry_points-p.stop_points))
            expected=F(p.units)*F(side*(p.entry_points-p.stop_points)+3+8+2+4+5+20,100000)+F(".15")
            self.assertEqual(F(p.sizing.stressed_loss_usd),expected)
            self.assertFalse(e.report().trading_authorized)
            self.assertFalse(e.report().research_accepted)

    def test_pending_uses_only_later_eligible_quote_and_account(self):
        e,r,b=ready()
        self.assertEqual(r.status,"entry_pending")
        self.assertIsNone(r.position)
        self.assertEqual(e.update_quote(quote(b.close_ms+50,b.close_x2)).status,"entry_pending")
        now=b.close_ms+100
        self.assertEqual(e.update_quote(quote(now,b.close_x2),account=account(now)).status,"open")

    def test_exclusive_expiry_even_if_price_reaches_trigger(self):
        e,r,b=ready()
        now=b.close_ms+5000
        r=e.update_quote(quote(now,b.close_x2),account=account(now))
        self.assertEqual((r.status,r.reason),("entry_rejected","entry_expired"))

    def test_pending_quote_gap_is_terminal_before_latency(self):
        e,r,b=ready(timing=Timing(3000,100,5000))
        now=b.close_ms+2001
        r=e.update_quote(quote(now,b.close_x2),account=account(now))
        self.assertEqual(r.reason,"entry_quote_discontinuity")
        now=b.close_ms+3000
        self.assertEqual(e.update_quote(quote(now,b.close_x2),account=account(now)),r)
        e,r,b=ready()
        self.assertEqual(e.advance(b.close_ms+2001).reason,"entry_quote_discontinuity")

    def test_config_id_is_fixed_and_cost_changes_identity(self):
        a=PullbackExecutionCase(PRIMARY,COSTS,TIMING).report()
        e,r,b=ready()
        self.assertEqual(a.policy_sha256,r.policy_sha256)
        self.assertIsNotNone(r.confirmation_policy_sha256)
        altered=PullbackExecutionCase(PRIMARY,replace(COSTS,stop_gap_points=21),TIMING)
        self.assertNotEqual(a.policy_sha256,altered.report().policy_sha256)

    def test_small_fixture_account_and_stale_account_reject(self):
        for equity,age,reason in ((D(100),0,"minimum_exceeds_budget"),
                                  (D(10000),2001,"stale_or_future_state")):
            e,r,b=ready()
            now=b.close_ms+100
            r=e.update_quote(quote(now,b.close_x2),account=account(now-age,equity))
            self.assertEqual((r.status,r.reason),("entry_rejected",reason))
            self.assertIsNone(r.position)

    def test_future_account_rejected_without_consuming_quote(self):
        e,r,b=ready()
        now=b.close_ms+100
        q=quote(now,b.close_x2)
        with self.assertRaises(ValueError):
            e.update_quote(q,account=account(now+1))
        self.assertEqual(e.update_quote(q,account=account(now)).status,"open")

    def test_missing_account_and_account_flags_fail_closed(self):
        for supplied,reason in ((False,"missing_account_fixture"),(True,"account_gate")):
            e,r,b=ready()
            now=b.close_ms+100
            a=replace(account(now),demo=False) if supplied else None
            r=e.update_quote(quote(now,b.close_x2),account=a)
            self.assertEqual(r.reason,reason)

    def test_entry_rechecks_current_spread_and_trigger(self):
        e,r,b=ready()
        now=b.close_ms+100
        r=e.update_quote(quote(now,b.close_x2,spread=41),account=account(now))
        self.assertEqual(r.reason,"entry_market_gate")
        e,r,b=ready()
        now=b.close_ms+100
        r=e.update_quote(quote(now,b.close_x2-4),account=account(now))
        self.assertEqual(r.reason,"entry_trigger_no_longer_reached")

    def test_entry_rejects_stop_breach_before_latency(self):
        e,r,b=ready()
        # An adverse observed quote arrives before entry latency.
        now=b.close_ms+50
        r=e.update_quote(quote(now,b.close_x2-100))
        self.assertEqual(r.reason,"entry_stop_already_breached")

    def test_stop_gap_uses_actual_quote_not_nominal_stop_and_costs_once(self):
        for side in (1,-1):
            e,p,b=entered(side=side)
            t=p.entry_ms+100
            q=side_quote(t,p.stop_points-side*100,side)
            r=e.update_quote(q)
            self.assertEqual((r.status,r.reason),("exit_pending","stop"))
            mark=p.stop_points-side*120
            r=e.update_quote(side_quote(t+100,mark,side,spread=41))
            self.assertEqual(r.status,"closed")
            tr=r.trade
            self.assertEqual(tr.exit_points,mark-side*3)
            self.assertEqual(F(tr.gross_usd),F(p.units)*F(side*(tr.exit_points-p.entry_points),100000))
            self.assertEqual(F(tr.commission_usd),F(p.units)*F(8,100000)+F(".10"))
            self.assertEqual(F(tr.financing_debit_usd),F(p.units)*F(2,100000)+F(".05"))
            self.assertEqual(F(tr.net_usd),F(tr.gross_usd)-F(tr.commission_usd)-F(tr.financing_debit_usd))
            self.assertTrue(tr.loss_exceeds_stress_estimate)

    def test_target_trigger_then_stop_has_protective_priority(self):
        e,p,b=entered()
        t=p.entry_ms+100
        r=e.update_quote(side_quote(t,p.target_points,1))
        self.assertEqual(r.reason,"target")
        r=e.update_quote(side_quote(t+50,p.stop_points-10,1))
        self.assertEqual(r.reason,"stop")
        self.assertEqual(r.exit_request.requested_ms,t)
        r=e.update_quote(side_quote(t+100,p.stop_points-20,1))
        self.assertEqual(r.trade.reason,"stop")
        self.assertEqual(r.trade.exit_points,p.stop_points-23)

    def test_target_is_observed_side_and_fill_is_later(self):
        e,p,b=entered()
        t=p.entry_ms+100
        r=e.update_quote(side_quote(t,p.target_points-1,1))
        self.assertEqual(r.status,"open")
        r=e.update_quote(side_quote(t+50,p.target_points,1))
        self.assertEqual(r.status,"exit_pending")
        r=e.update_quote(side_quote(t+150,p.target_points-5,1))
        self.assertEqual(r.trade.exit_points,p.target_points-8)
        self.assertEqual(r.trade.reason,"target")

    def test_silence_never_fabricates_close_and_fresh_side_needed(self):
        e,p,b=entered()
        t=p.entry_ms+HOLD_MS
        r=e.advance(t)
        self.assertEqual(r.reason,"time")
        self.assertIsNotNone(r.position)
        self.assertIsNone(r.trade)
        stale=TimedQuote(t+100,p.entry_ms+1,t+100,p.entry_points,p.entry_points+3)
        self.assertEqual(e.update_quote(stale).status,"exit_pending")
        r=e.update_quote(side_quote(t+200,p.entry_points,1))
        self.assertEqual(r.trade.reason,"time")

    def test_missing_m1_requests_exit_without_midpoint_fill(self):
        e,p,b=entered()
        later=m1(b.close_ms+MINUTE_MS,b.close_x2-10,b.close_x2+10)
        r=e.update_m1(later,asof_ms=later.close_ms)
        self.assertEqual(r.reason,"missing_m1_gap")
        self.assertIsNone(r.trade)
        self.assertIsNotNone(r.position)

    def test_quote_gap_requests_liquidation_not_invented_fill(self):
        e,p,b=entered()
        t=p.entry_ms+6000
        r=e.update_quote(side_quote(t,p.entry_points,1))
        self.assertEqual(r.reason,"quote_discontinuity")
        self.assertIsNone(r.trade)
        r=e.update_quote(side_quote(t+100,p.stop_points-50,1))
        self.assertEqual(r.trade.reason,"stop")

    def test_m5_exit_requires_two_complete_post_entry_buckets(self):
        for mode in EXIT_MODES:
            e,p,b=entered(candidate=replace(PRIMARY,exit_mode=mode))
            now=p.entry_ms
            # Continue M1 sequence. M5 closes are flat; first bucket opened
            # before entry, first eligible pair takes >10 minutes.
            start=b.close_ms
            stamp=start
            qmid=b.close_x2
            for i in range(15):
                candle=m1(stamp,qmid-4,qmid+4,qmid)
                for t in range(now+1000,candle.close_ms,1000):
                    e.update_quote(quote(t,qmid))
                e.update_quote(quote(candle.close_ms,qmid))
                now=candle.close_ms
                r=e.update_m1(candle,asof_ms=now)
                stamp+=MINUTE_MS
                if r.status=="exit_pending":
                    break
            if mode==EXIT_MODES[1]:
                self.assertEqual(r.reason,"m5_momentum_loss")
                self.assertGreaterEqual(now-p.entry_ms,10*MINUTE_MS)
                self.assertIsNone(r.trade)
                self.assertEqual(e.update_quote(quote(now+100,qmid)).trade.reason,"m5_momentum_loss")
            else:
                self.assertEqual(r.status,"open")

    def test_exact_accounting_is_context_independent(self):
        e,p,b=entered()
        t=p.entry_ms+100
        with localcontext() as ctx:
            ctx.prec=2
            e.update_quote(side_quote(t,p.stop_points,1))
            trade=e.update_quote(side_quote(t+100,p.stop_points-5,1)).trade
        self.assertEqual(F(trade.net_usd),F(trade.gross_usd)-F(trade.commission_usd)-F(trade.financing_debit_usd))

    def test_case_does_not_accept_unknown_candidates_or_reserved_time(self):
        with self.assertRaises(ValueError):
            Candidate("best_after_backtest","close_break",EXIT_MODES[0])
        with self.assertRaises(ValueError):
            Timing(5000,1,5000)
        e,r,b=ready()
        with self.assertRaises(ValueError):
            e.advance(END_MS)
        self.assertEqual(e.report(),r)


if __name__ == "__main__":
    unittest.main()
