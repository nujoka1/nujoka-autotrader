"""Exact synthetic units and price/aggregation oracle tests."""
import csv
import io
import random
import tempfile
import unittest
from datetime import timedelta
from decimal import Decimal as D, localcontext
from pathlib import Path

from autotrader import price_units as u, warehouse, candle_store as c, warehouse_parity as parity
from autotrader.tick_execution import Tick, Intent, Costs, replay


class PriceUnitTests(unittest.TestCase):
    def test_exact_price_independent_of_decimal_context(self):
        for precision in (1,2,6,28):
            with self.subTest(precision=precision),localcontext() as ctx:
                ctx.prec=precision
                self.assertEqual(warehouse.integer_price("1.23456"),123456)
                self.assertEqual(warehouse.integer_price("1.23456000"),123456)
                self.assertEqual(u.points_to_quote(u.PointPrice(123456)),D("1.23456"))
                self.assertEqual(u.doubled_to_quote(u.DoubledPointPrice(246913)),D("1.234565"))
                self.assertEqual(u.points_to_pips(u.PointDelta(-11)),D("-1.1"))
                self.assertEqual(u.doubled_to_pips(u.DoubledPointDelta(1)),D("0.05"))

    def test_rounded_fractional_prices_rejected_at_any_context_precision(self):
        for value in ("1.23456000000000000000000000001","1.234561","0.000001"):
            for precision in (2,28,50):
                with self.subTest(value=value,precision=precision),localcontext() as ctx:
                    ctx.prec=precision
                    with self.assertRaises(ValueError):
                        warehouse.integer_price(value)

    def test_overflow_nonfinite_and_float_deny(self):
        for value in ("1e100000000","1e-100000000","NaN","Infinity","-1","0","1_000",1.23,True):
            with self.subTest(value=value),self.assertRaises(ValueError):
                warehouse.integer_price(value)
        with self.assertRaises(ValueError):
            u.quote_x2(u.MAX_POINT_PRICE+1,u.MAX_POINT_PRICE+1)

    def test_signed_int64_and_midpoint_bounds(self):
        bid,ask,mid=u.quote_x2(u.MAX_POINT_PRICE-1,u.MAX_POINT_PRICE)
        self.assertEqual(ask,2*u.MAX_POINT_PRICE)
        self.assertLessEqual(ask,u.MAX_INT64)
        self.assertEqual(mid,2*u.MAX_POINT_PRICE-1)
        self.assertEqual(u.parse_source_volume(str(u.MAX_INT64)),u.MAX_INT64)
        with self.assertRaises(ValueError):
            u.parse_source_volume(str(u.MAX_INT64+1))
        for b,a in ((2,1),(0,1),(True,2),(1,False)):
            with self.assertRaises(ValueError):
                u.quote_x2(b,a)

    def test_exact_pip_relation_and_odd_midpoint(self):
        b,a,m=u.quote_x2(100000,100001)
        self.assertEqual((b,a,m),(200000,200002,200001))
        self.assertEqual(u.doubled_to_quote(m),D("1.000005"))
        self.assertEqual(u.points_to_pips(u.PointDelta(10)),D("1"))
        self.assertEqual(u.doubled_to_pips(u.DoubledPointDelta(20)),D("1"))
        for value in (-11,0,1,123456):
            self.assertEqual(u.points_to_pips(u.PointDelta(value)),u.doubled_to_pips(u.DoubledPointDelta(2*value)))

    def test_warehouse_csv_rejects_submillisecond_and_reversed_timestamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ticks.csv"
            for body in ("20170301 00:00:00.1234,1.00000,1.00001,1\n",
                         "20170301 00:00:00.123,1.00000,1.00001,1\n20170301 00:00:00.122,1.00000,1.00001,1\n",
                         "20170301 00:00:00.123,1.00000,1.00001,0.1\n"):
                path.write_text("DateTime,Bid,Ask,Volume\n"+body)
                with self.subTest(body=body),self.assertRaises(ValueError):
                    list(warehouse.batches(path,1))

    def test_warehouse_csv_preserves_equal_time_order_and_volume(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ticks.csv"
            path.write_text("DateTime,Bid,Ask,Volume\n20170301 00:00:00.123,1.00000,1.00001,0\n"
                            "20170301 00:00:00.123,1.00001,1.00002,2.0\n")
            self.assertEqual([row[1:] for batch in warehouse.batches(path,1) for row in batch],
                             [(100000,100001,0),(100001,100002,2)])

    def test_long_and_short_fill_costs_are_points_not_doubled_units(self):
        costs=Costs(latency_ms=0,slippage_points=2,commission_points=3,max_spread_points=10)
        # 100002 ask entry +2, then 100020 bid target mark, subsequent bid 100021 -2.
        long=replay([Tick(1,100000,100002),Tick(2,100020,100022),Tick(3,100021,100023)],
                    [Intent(0,1,10,10)],costs)["trades"][0]
        self.assertEqual((long.entry,long.exit,long.gross_points,long.net_points),(100004,100019,15,12))
        self.assertEqual(u.points_to_pips(u.PointDelta(long.net_points)),D("1.2"))
        short=replay([Tick(1,100020,100022),Tick(2,100000,100002),Tick(3,99999,100001)],
                     [Intent(0,-1,10,10)],costs)["trades"][0]
        self.assertEqual((short.entry,short.exit,short.gross_points,short.net_points),(100018,100003,15,12))

    @staticmethod
    def fixture():
        rng=random.Random(871)
        minute=0
        rows=[]
        for _ in range(300):
            minute+=rng.choice((0,0,1,2,15,60))
            bid=rng.randrange(95000,120000)
            ask=bid+rng.randrange(0,30)
            rows.append((c.EPOCH+timedelta(minutes=minute),bid,ask))
        return rows

    @staticmethod
    def output(rows,derive):
        result={}
        n,observed=derive(rows,lambda k,v:result.setdefault(k,[]).append(list(v)))
        return result,n,observed

    def test_direct_and_fast_aggregation_match_independent_grouping_oracle(self):
        rows=self.fixture()
        expected={}
        for t,b,a in rows:
            minute=(t-c.EPOCH)//timedelta(minutes=1)
            for period in c.PERIODS:
                for side,p in (("bid",2*b),("ask",2*a),("mid",b+a)):
                    expected.setdefault((period,side),{}).setdefault(minute//period*period,[]).append(p)
        oracle={k:[[stamp,prices[0],max(prices),min(prices),prices[-1],len(prices)]
                   for stamp,prices in sorted(buckets.items())] for k,buckets in expected.items()}
        direct,n,seen=self.output(rows,c.derive)
        fast,n2,seen2=self.output(rows,c.derive_fast)
        self.assertEqual(direct,oracle)
        self.assertEqual(fast,oracle)
        self.assertEqual((n,seen),(n2,seen2))
        self.assertEqual(n,len(rows))
        for values in fast.values():
            self.assertEqual(sum(row[-1] for row in values),len(rows))

    def test_mid_extrema_are_per_tick_not_average_of_side_extrema(self):
        rows=[(c.EPOCH,100000,100010),(c.EPOCH+timedelta(seconds=1),100004,100005)]
        for fn in (c.derive,c.derive_fast):
            result,_,_=self.output(rows,fn)
            self.assertEqual(result[(1,"mid")],[[0,200010,200010,200009,200009,2]])
            self.assertNotEqual(result[(1,"mid")][0][2],(result[(1,"bid")][0][2]+result[(1,"ask")][0][2])//2)

    def test_minute_and_m15_boundary_and_gap_no_synthetic_bars(self):
        rows=[(c.EPOCH+timedelta(minutes=14,seconds=59,milliseconds=999),100000,100001),
              (c.EPOCH+timedelta(minutes=15),100001,100002),
              (c.EPOCH+timedelta(minutes=45),100002,100003)]
        out,_,_=self.output(rows,c.derive_fast)
        self.assertEqual([x[0] for x in out[(15,"mid")]],[0,15,45])
        self.assertEqual([x[0] for x in out[(1,"mid")]],[14,15,45])

    def test_candle_rejects_overflow_and_submillisecond_timestamp(self):
        for fn in (c.derive,c.derive_fast):
            for rows in ([(c.EPOCH,u.MAX_POINT_PRICE+1,u.MAX_POINT_PRICE+1)],
                         [(c.EPOCH+timedelta(microseconds=1),100000,100001)]):
                with self.subTest(fn=fn.__name__,rows=rows),self.assertRaises(ValueError):
                    self.output(rows,fn)

    def readers(self,rows,mutation=None):
        results,_,_=self.output(rows,c.derive_fast)
        out={}
        for key,values in results.items():
            records=[[(c.EPOCH+timedelta(minutes=v[0])).isoformat(),*[str(x) for x in v[1:]]] for v in values]
            if mutation is not None:
                mutation(key,records)
            out[key]=iter([c.CANDLE_HEADER,*records])
        return out

    def test_all_21_streams_exact_comparison(self):
        rows=self.fixture()
        n,seen,counts=parity.compare_candle_rows(iter(rows),self.readers(rows))
        self.assertEqual(n,len(rows))
        self.assertEqual(len(counts),21)
        self.assertTrue(seen)

    def test_candle_parity_rejects_modified_row_or_extra_row(self):
        rows=self.fixture()
        for mutation in (
            lambda key,v:v[0].__setitem__(1,"1") if key==(15,"mid") else None,
            lambda key,v:v.append(v[-1]) if key==(1,"bid") else None,
            lambda key,v:v.pop() if key==(60,"ask") else None):
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                parity.compare_candle_rows(iter(rows),self.readers(rows,mutation))
