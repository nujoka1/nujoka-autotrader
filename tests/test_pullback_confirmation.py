import unittest
from dataclasses import replace
from datetime import datetime, timezone

from autotrader.market_conditions import TimedQuote
from autotrader.momentum_pullback import CompletedMid, MINUTE_MS, END_MS
from autotrader.pullback_confirmation import PullbackConfirmation, CONFIRMATIONS

MID = 220_001


def ms(day, hour, minute=0):
    return int(datetime.fromisoformat(day).replace(hour=hour, minute=minute,
                tzinfo=timezone.utc).timestamp()*1000)


def m1(stamp, lo, hi, close=None, count=10):
    close = hi if close is None else close
    return CompletedMid(stamp, stamp+MINUTE_MS,1,lo,hi,lo,close,count)


def reflect(bar):
    return replace(bar,open_x2=2*MID-bar.open_x2,high_x2=2*MID-bar.low_x2,
                   low_x2=2*MID-bar.high_x2,close_x2=2*MID-bar.close_x2)


def quote(now, mid, *, spread=None, age=0):
    if spread is None:
        spread = 3 if mid % 2 else 2
    assert (mid-spread)%2 == 0
    bid=(mid-spread)//2
    return TimedQuote(now, now-age, now, bid,bid+spread)


def warm_and_form(*, side=1, with_quotes=True, delay=0, first_mid=None,
                  start=None):
    engine = PullbackConfirmation()
    end = ms("2018-01-16",13) if start is None else start
    for i in range(81*15):
        b=m1(end-(81*15-i)*MINUTE_MS,MID-100,MID+100,MID)
        engine.update_m1(b,asof_ms=b.available_ms)
    bars=[m1(end+i*MINUTE_MS,MID-10,MID+10) for i in range(15)]
    for i in range(15):
        center=MID+20*i
        half=40 if i>=12 else 12
        bars.append(m1(end+(15+i)*MINUTE_MS,center-half,center+half))
    peak=bars[-1].high_x2
    bars.append(m1(end+30*MINUTE_MS,peak-70,peak-10))
    if side == -1:
        bars=list(map(reflect,bars))
    for b in bars[:-1]:
        engine.update_m1(b,asof_ms=b.available_ms)
    formation=bars[-1]
    now=formation.available_ms+delay
    inside=formation.close_x2 if first_mid is None else first_mid
    if with_quotes:
        for i in range(22):
            engine.update_quote(quote(now-(21-i)*50,inside))
    event=engine.update_m1(formation,asof_ms=now)
    assert event is not None, "fixture did not form"
    return engine,event


def feed_through(engine, first, last, mid, *, final_mid=None, final_spread=None):
    """Continuous observed quote events, max 1 second between fixtures."""
    for stamp in range(first+1000,last,1000):
        result=engine.update_quote(quote(stamp,mid))
        if result is not None:
            raise AssertionError(result.reason)
    if last>first:
        return engine.update_quote(quote(last, mid if final_mid is None else final_mid,
                                         spread=final_spread))
    return None


def next_bar(event, *, count=12, expand=True, touch_only=False, adverse=False, minute=1):
    s=event.setup
    trigger=s.trigger_mid_x2
    # Construct long-normalized bar then reflect for short.
    t=trigger if s.side==1 else 2*MID-trigger
    low=t-66 if expand else t-46
    high=t+14
    if adverse:
        low=(s.invalidation_mid_x2 if s.side==1 else 2*MID-s.invalidation_mid_x2)
    close=t-1 if touch_only else t
    b=m1(s.formed_close_ms+(minute-1)*MINUTE_MS,low,high,close,count)
    return b if s.side==1 else reflect(b)


def settle(engine,event,b,*,final_mid=None,final_spread=None,last_delta=0):
    s=event.setup
    mid=event.formation_bar.close_x2
    # The final quote's midpoint remains beyond/in line with the confirmed close.
    if final_mid is None:
        final_mid=b.close_x2
    terminal=feed_through(engine,event.asof_ms,b.close_ms+last_delta,mid,
                          final_mid=final_mid,final_spread=final_spread)
    if terminal is not None:
        return terminal
    return engine.update_m1(b,asof_ms=b.close_ms)


class ConfirmationTests(unittest.TestCase):
    def test_long_and_short_confirm_only_at_later_completed_close(self):
        for side in (1,-1):
            with self.subTest(side=side):
                engine,event=warm_and_form(side=side)
                self.assertEqual(event.status,"armed")
                self.assertEqual(len(event.variants),6)
                self.assertEqual(tuple(v.confirmation_variant for v in event.variants[:2]),
                                 CONFIRMATIONS)
                self.assertEqual(sum(v.status=="armed" for v in event.variants),4)
                self.assertTrue(all(v.status!="confirmed" for v in event.variants))
                b=next_bar(event)
                result=settle(engine,event,b)
                self.assertEqual(result.status,"confirmed")
                self.assertEqual(result.asof_ms,b.close_ms)
                self.assertEqual(result.decision_bar,b)
                self.assertEqual(result.setup.side,side)
                self.assertEqual(sum(v.status=="confirmed" for v in result.variants),4)
                self.assertEqual(result.formation_gate,event.formation_gate)
                self.assertFalse(result.trading_authorized)
                self.assertFalse(result.news_checked)
                self.assertFalse(any(v.trading_authorized for v in result.variants))

    def test_formation_without_quote_gate_cannot_resurrect(self):
        engine,event=warm_and_form(with_quotes=False)
        self.assertEqual(event.status,"formation_rejected")
        self.assertTrue(all(v.status=="formation_blocked" for v in event.variants))
        b=next_bar(event)
        for stamp in range(event.asof_ms+1000,b.close_ms+1,1000):
            engine.update_quote(quote(stamp,b.close_x2))
        self.assertIsNone(engine.update_m1(b,asof_ms=b.close_ms))

    def test_formation_quote_already_through_trigger_rejected(self):
        # Peak = MID + 320, trigger = peak - 10 + 4.
        _,event=warm_and_form(first_mid=MID+314)
        self.assertEqual(event.status,"formation_rejected")
        self.assertTrue(all("formation_quote_already_broken" in v.blockers
                            for v in event.variants))

    def test_formation_quote_at_invalidation_rejected(self):
        _, event=warm_and_form(first_mid=MID+244)
        self.assertEqual(event.status,"formation_rejected")
        self.assertTrue(all("formation_quote_invalidated" in v.blockers
                            for v in event.variants))

    def test_intrabar_quote_crossing_is_not_confirmation(self):
        engine,event=warm_and_form()
        self.assertIsNone(engine.update_quote(quote(event.asof_ms+50,
                                                    event.setup.trigger_mid_x2)))
        # High touches but close does not break; no confirmation.
        b=next_bar(event,touch_only=True)
        self.assertIsNone(feed_through(engine,event.asof_ms+50,b.close_ms,
                                      event.formation_bar.close_x2))
        self.assertIsNone(engine.update_m1(b,asof_ms=b.close_ms))

    def test_both_levels_in_one_bar_invalidation_wins(self):
        for side in (1,-1):
            engine,event=warm_and_form(side=side)
            result=settle(engine,event,next_bar(event,adverse=True))
            self.assertEqual((result.status,result.reason),("cancelled","bar_invalidation"))
            self.assertFalse(any(v.status=="confirmed" for v in result.variants))

    def test_quote_invalidation_is_terminal_even_after_rebound(self):
        engine,event=warm_and_form()
        result=engine.update_quote(quote(event.asof_ms+50,
                                        event.setup.invalidation_mid_x2))
        self.assertEqual(result.reason,"quote_invalidation")
        b=next_bar(event)
        self.assertIsNone(feed_through(engine,event.asof_ms+50,b.close_ms,b.close_x2))
        self.assertIsNone(engine.update_m1(b,asof_ms=b.close_ms))

    def test_proxy_ablation_is_strict_and_first_break_terminal(self):
        for count,expand,expected in ((10,True,"confirmation_activity_not_expanded"),
                                      (12,False,"confirmation_range_not_expanded")):
            engine,event=warm_and_form()
            b=next_bar(event,count=count,expand=expand)
            result=settle(engine,event,b)
            base,proxy=result.variants[:2]
            self.assertEqual(base.status,"confirmed")
            self.assertEqual(proxy.status,"confirmation_blocked")
            self.assertIn(expected,proxy.blockers)
            later=next_bar(event,minute=2)
            self.assertIsNone(engine.update_m1(later,asof_ms=later.close_ms))

    def test_confirmation_rechecks_current_spread_not_formation_only(self):
        engine,event=warm_and_form()
        self.assertEqual(event.formation_gate.condition.status,"observations_ready")
        b=next_bar(event)
        result=settle(engine,event,b,final_spread=41)
        self.assertEqual(result.status,"confirmation_rejected")
        self.assertIn("wide_spread",result.variants[0].blockers)
        self.assertIn("spread_expansion",result.variants[0].blockers)

    def test_quote_must_remain_beyond_trigger_at_confirmation(self):
        engine,event=warm_and_form()
        b=next_bar(event)
        result=settle(engine,event,b,final_mid=event.formation_bar.close_x2)
        self.assertEqual(result.status,"confirmation_rejected")
        self.assertIn("confirmation_quote_not_beyond_trigger",result.variants[0].blockers)

    def test_quote_from_before_close_cannot_confirm(self):
        engine,event=warm_and_form()
        b=next_bar(event)
        result=settle(engine,event,b,last_delta=-1)
        self.assertEqual(result.status,"confirmation_rejected")
        self.assertIn("confirmation_quote_precedes_close",result.variants[0].blockers)

    def test_delayed_formation_cannot_use_partial_preformation_minute(self):
        engine,event=warm_and_form(delay=100)
        result=settle(engine,event,next_bar(event))
        self.assertEqual(result.status,"confirmation_rejected")
        self.assertIn("confirmation_minute_not_after_formation",result.variants[0].blockers)

    def test_receipt_discontinuity_and_explicit_silence_cancel(self):
        engine,event=warm_and_form()
        result=engine.update_quote(quote(event.asof_ms+2001,event.formation_bar.close_x2))
        self.assertEqual(result.reason,"quote_discontinuity")
        engine,event=warm_and_form()
        self.assertIsNone(engine.advance(event.asof_ms+2000))
        result=engine.advance(event.asof_ms+2001)
        self.assertEqual(result.reason,"quote_discontinuity")

    def test_completed_bar_observing_quote_silence_cancels_before_break(self):
        engine,event=warm_and_form()
        b=next_bar(event,touch_only=True)
        result=engine.update_m1(b,asof_ms=b.close_ms)
        self.assertEqual(result.reason,"quote_discontinuity")
        self.assertEqual(result.status,"cancelled")

    def test_missing_minute_cancels_even_if_later_bar_breaks(self):
        engine,event=warm_and_form()
        b=next_bar(event,minute=2)
        result=engine.update_m1(b,asof_ms=b.close_ms)
        self.assertEqual(result.reason,"missing_m1_gap")
        self.assertFalse(any(v.status=="confirmed" for v in result.variants))

    def test_exact_expiry_boundary_rejects_break(self):
        engine,event=warm_and_form()
        result=engine.advance(event.setup.expires_ms)
        self.assertEqual((result.status,result.reason),("expired","setup_expired"))
        self.assertIsNone(engine.advance(event.setup.expires_ms+1))

    def test_completed_close_at_expiry_cannot_confirm_even_with_fresh_quote(self):
        engine,event=warm_and_form()
        prev=event.asof_ms
        for minute in (1,2):
            b=next_bar(event,touch_only=True,minute=minute)
            self.assertIsNone(feed_through(engine,prev,b.close_ms,
                                           event.formation_bar.close_x2))
            self.assertIsNone(engine.update_m1(b,asof_ms=b.close_ms))
            prev=b.close_ms
        b=next_bar(event,minute=3)
        self.assertEqual(b.close_ms,event.setup.expires_ms)
        self.assertIsNone(feed_through(engine,prev,b.close_ms-1,
                                       event.formation_bar.close_x2,
                                       final_mid=b.close_x2))
        result=engine.update_m1(b,asof_ms=b.close_ms)
        self.assertEqual(result.status,"expired")
        self.assertFalse(any(v.status=="confirmed" for v in result.variants))

    def test_market_variant_cannot_resurrect_on_later_normal_high_state(self):
        engine,event=warm_and_form()
        self.assertEqual(event.variants[-1].status,"formation_blocked")
        result=settle(engine,event,next_bar(event))
        self.assertEqual(result.variants[-1],event.variants[-1])

    def test_session_recheck_blocks_overlap_after_london_close(self):
        engine,event=warm_and_form(start=ms("2018-01-16",16,28))
        self.assertEqual(event.status,"armed")
        self.assertEqual(event.variants[2].status,"armed")
        result=settle(engine,event,next_bar(event))
        self.assertEqual(result.variants[0].status,"confirmed")
        self.assertEqual(result.variants[2].status,"confirmation_blocked")
        self.assertIn("outside_candidate_session",result.variants[2].blockers)

    def test_invalid_input_does_not_consume_setup_and_prefix_is_stable(self):
        engine,event=warm_and_form()
        with self.assertRaises(ValueError):
            engine.advance(event.asof_ms-1)
        with self.assertRaises(ValueError):
            engine.advance(END_MS)
        b=next_bar(event)
        with self.assertRaises(ValueError):
            engine.update_m1(b,asof_ms=b.close_ms-1)
        first=settle(engine,event,b)
        other,formation=warm_and_form()
        second=settle(other,formation,b)
        self.assertEqual(first,second)
        self.assertEqual(event,formation)
        self.assertEqual(event.policy_sha256,first.policy_sha256)


if __name__ == "__main__":
    unittest.main()
