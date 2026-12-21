import unittest
from dataclasses import replace
from datetime import datetime, timezone

from autotrader.candle_store import derive_fast
from autotrader.momentum_pullback import (
    CompletedMid, MomentumPullback, MINUTE_MS, START_MS, END_MS,
    SPEC_SHA256, completed_m1,
)
from autotrader.tick_execution import Tick

BASE = START_MS
MID = 220_001


def bar(i, low=MID-10, high=MID+10, *, delay=0):
    stamp = BASE + i * MINUTE_MS
    return CompletedMid(stamp, stamp+MINUTE_MS+delay, 1, low, high,
                        low, high, 3)


def fixture():
    prior = [bar(i) for i in range(15)]
    impulse = []
    for i in range(15):
        mid = MID + 20*i
        half_range = 40 if i >= 12 else 12
        impulse.append(bar(15+i, mid-half_range, mid+half_range))
    peak = impulse[-1].high_x2
    return prior + impulse + [bar(30, peak-70, peak-10)]


def reflect(b):
    k = 2*MID
    return replace(b, open_x2=k-b.open_x2, high_x2=k-b.low_x2,
                   low_x2=k-b.high_x2, close_x2=k-b.close_x2)


def run(bars):
    stream = MomentumPullback()
    return stream, [stream.push(b, asof_ms=b.available_ms) for b in bars]


class MomentumTests(unittest.TestCase):
    def test_odd_midpoint_and_equal_timestamp_source_order(self):
        ticks = [Tick(BASE, 110_000, 110_001),
                 Tick(BASE+1, 110_010, 110_011),
                 Tick(BASE+1, 109_990, 109_991)]
        b = completed_m1(BASE, BASE+MINUTE_MS, ticks)
        self.assertEqual((b.open_x2,b.high_x2,b.low_x2,b.close_x2,b.tick_count),
                         (220_001,220_021,219_981,219_981,3))

    def test_m1_and_complete_m5_match_existing_candle_aggregation(self):
        ticks = [Tick(BASE+i*MINUTE_MS+j, 110_000+i+j, 110_001+i+j)
                 for i in range(5) for j in (0, 17, 4_000)]
        bars = [completed_m1(BASE+i*MINUTE_MS, BASE+(i+1)*MINUTE_MS,
                            ticks[3*i:3*i+3]) for i in range(5)]
        emitted = {}
        derive_fast(((datetime.fromtimestamp(t.ms/1000, timezone.utc),
                      t.bid,t.ask) for t in ticks),
                    lambda key, row: emitted.setdefault(key, []).append(row))
        _, obs = run(bars)
        def row(b):
            return [b.open_ms//MINUTE_MS,b.open_x2,b.high_x2,b.low_x2,
                    b.close_x2,b.tick_count]
        self.assertEqual([row(b) for b in bars], emitted[(1,"mid")])
        self.assertTrue(all(o.m5 is None for o in obs[:-1]))
        self.assertEqual(row(obs[-1].m5), emitted[(5,"mid")][0])

    def test_tick_outside_minute_empty_or_reversed_rejected(self):
        for ticks in ([], [Tick(BASE+MINUTE_MS, 1, 2)],
                      [Tick(BASE+1,1,2),Tick(BASE,1,2)]):
            with self.subTest(ticks=ticks), self.assertRaises(ValueError):
                completed_m1(BASE, BASE+MINUTE_MS, ticks)

    def test_boundary_checked_before_tick_iteration(self):
        def forbidden():
            self.fail("iterator opened")
            yield
        for start, available in ((END_MS,END_MS+MINUTE_MS),
                                 (BASE,BASE+MINUTE_MS-1),
                                 (BASE+1,BASE+MINUTE_MS+1)):
            with self.assertRaises(ValueError):
                completed_m1(start, available, forbidden())

    def test_future_and_duplicate_rejection_does_not_mutate(self):
        stream = MomentumPullback()
        b = bar(0, delay=30)
        with self.assertRaises(ValueError):
            stream.push(b, asof_ms=b.close_ms)
        self.assertEqual(stream.push(b, asof_ms=b.available_ms).status,
                         "warming_up")
        with self.assertRaises(ValueError):
            stream.push(b, asof_ms=b.available_ms)
        self.assertEqual(stream.push(bar(1), asof_ms=bar(1).available_ms).status,
                         "warming_up")

    def test_invalid_bar_types_alignment_ohlc_and_count(self):
        for args in ({"open_ms":BASE+1}, {"period":True}, {"tick_count":0},
                     {"low_x2":MID+100}, {"high_x2":float(MID+100)}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                replace(bar(0), **args)

    def test_partial_m5_and_gap_reset(self):
        _, obs = run([bar(i) for i in (1,2,3,4,5,6,7,8,9,11,12,13,14)])
        self.assertTrue(all(o.m5 is None for o in obs[:8]))
        self.assertEqual(obs[8].m5.open_ms,BASE+5*MINUTE_MS)
        self.assertTrue(obs[9].gap_reset)
        self.assertTrue(all(o.m5 is None for o in obs[9:]))

    def test_delayed_m5_is_not_backdated(self):
        stream = MomentumPullback()
        for i in range(4):
            stream.push(bar(i),asof_ms=bar(i).available_ms)
        b = bar(4, delay=100)
        asof = b.available_ms+20
        m5 = stream.push(b,asof_ms=asof).m5
        self.assertEqual(m5.available_ms,asof)
        self.assertEqual(m5.close_ms,BASE+5*MINUTE_MS)
        with self.assertRaises(ValueError):
            stream.push(bar(5),asof_ms=asof-1)

    def test_frozen_long_and_short_setup_symmetry_and_buffers(self):
        bars = fixture()
        _, long = run(bars)
        _, short = run(list(map(reflect,bars)))
        self.assertTrue(all(x.setup is None for x in long[:-1]))
        a,b = long[-1].setup,short[-1].setup
        self.assertEqual((a.side,b.side),(1,-1))
        self.assertEqual(a.trigger_mid_x2,bars[-1].high_x2+4)
        self.assertEqual(a.invalidation_mid_x2,bars[-1].low_x2-6)
        self.assertEqual(b.trigger_mid_x2,2*MID-a.trigger_mid_x2)
        self.assertEqual(b.invalidation_mid_x2,2*MID-a.invalidation_mid_x2)
        self.assertEqual(a.observed_ms,bars[-1].available_ms)
        self.assertEqual(a.expires_ms,a.formed_close_ms+3*MINUTE_MS)
        self.assertEqual(long[-1].spec_sha256,SPEC_SHA256)
        self.assertFalse(a.trading_authorized)
        self.assertFalse(long[-1].trading_authorized)

    def test_flat_deep_and_noncontracting_pullback_abstain(self):
        bars = fixture()
        deep = bar(30,MID-100,bars[-1].high_x2)
        broad = bar(30,bars[-1].high_x2-90,bars[-1].high_x2)
        for rows in ([bar(i) for i in range(40)],
                     bars[:-1]+[deep],bars[:-1]+[broad]):
            self.assertIsNone(run(rows)[1][-1].setup)

    def test_invalidation_and_expiry_no_rearming_same_peak(self):
        stream, obs = run(fixture())
        s = obs[-1].setup
        b = bar(31,s.invalidation_mid_x2,s.trigger_mid_x2+10)
        self.assertEqual(stream.push(b,asof_ms=b.available_ms).status,
                         "invalidated")
        stream, obs = run(fixture())
        for i in (31,32,33):
            b = bar(i,s.invalidation_mid_x2+1,s.trigger_mid_x2-1)
            result = stream.push(b,asof_ms=b.available_ms)
        self.assertEqual(result.status,"expired")
        b = bar(34,s.invalidation_mid_x2+1,s.trigger_mid_x2-1)
        self.assertIsNone(stream.push(b,asof_ms=b.available_ms).setup)

    def test_gap_drops_armed_setup_and_warmup(self):
        stream, obs = run(fixture())
        self.assertIsNotNone(obs[-1].setup)
        b = bar(32)
        decision = stream.push(b,asof_ms=b.available_ms)
        self.assertEqual(decision.status,"gap_reset")
        self.assertIsNone(decision.setup)
        self.assertIsNone(decision.m5)
        b = bar(33)
        self.assertEqual(stream.push(b,asof_ms=b.available_ms).status,
                         "warming_up")

    def test_late_setup_cannot_be_armed_at_expiry(self):
        bars = fixture()
        stream, _ = run(bars[:-1])
        last = bars[-1]
        self.assertIsNone(stream.push(last, asof_ms=last.close_ms+3*MINUTE_MS).setup)

    def test_frozen_hypothesis_fingerprint(self):
        self.assertEqual(SPEC_SHA256,
                         "fb0bb5de7938d4d4db82934ba14703ee09ad515112a64be85bffe4176182ba49")

    def test_backward_availability_and_clock_rejected(self):
        stream = MomentumPullback()
        first = bar(0,delay=2*MINUTE_MS)
        stream.push(first,asof_ms=first.available_ms)
        second = bar(1)
        with self.assertRaises(ValueError):
            stream.push(second,asof_ms=first.available_ms)
        second = bar(1,delay=MINUTE_MS)
        with self.assertRaises(ValueError):
            stream.push(second,asof_ms=first.available_ms-1)
        self.assertEqual(stream.push(second,asof_ms=first.available_ms).status,
                         "warming_up")

    def test_weekend_like_gap_does_not_carry_partial_context(self):
        _, obs = run([bar(i) for i in (0,1,2,3,4,5,6,7,2888,2889)])
        self.assertIsNotNone(obs[4].m5)
        self.assertTrue(obs[-2].gap_reset)
        self.assertIsNone(obs[-2].m5)
        self.assertIsNone(obs[-1].m5)

    def test_utc_minutes_do_not_shift_at_dst_transition(self):
        # Synthetic timestamps spanning 2017-03-12 07:00 UTC, US DST.
        start = int(datetime(2017,3,12,6,55,tzinfo=timezone.utc).timestamp()*1000)
        bars = [replace(bar(i),open_ms=start+i*MINUTE_MS,
                        available_ms=start+(i+1)*MINUTE_MS) for i in range(10)]
        _, obs = run(bars)
        self.assertFalse(any(o.gap_reset for o in obs))
        self.assertEqual(obs[4].m5.close_ms,start+5*MINUTE_MS)
        self.assertEqual(obs[9].m5.close_ms,start+10*MINUTE_MS)

    def test_prefix_invariant_to_future_bars(self):
        bars = fixture()
        a = run(bars)[1]
        future = [bar(31,MID-1000,MID+1000),bar(32),bar(33),bar(34)]
        b = run(bars+future)[1]
        self.assertEqual(a,b[:len(a)])


if __name__ == "__main__":
    unittest.main()
