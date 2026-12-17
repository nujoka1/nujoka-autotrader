import random
import unittest
from collections import defaultdict
from datetime import timedelta, date
from autotrader.candle_store import derive,derive_fast,EPOCH,build

def capture(fn,rows):
    out=defaultdict(list)
    result=fn(iter(rows),lambda k,v:out[k].append(tuple(v)))
    return result,dict(out)

class FastCandleTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(capture(derive,[]),capture(derive_fast,[]))
    def test_randomized_exact_parity(self):
        rng=random.Random(9182)
        for _ in range(20):
            rows=[]
            ms=0
            for i in range(2500):
                ms+=rng.choice((0,1,100,1000,60000,180000,86400000))
                b=rng.randint(100000,110000)
                rows.append((EPOCH+timedelta(milliseconds=ms),b,b+rng.randint(0,50)))
            self.assertEqual(capture(derive,rows),capture(derive_fast,rows))
    def test_mid_extrema_and_order(self):
        rows=[(EPOCH,100,120),(EPOCH,105,106),(EPOCH+timedelta(minutes=1),99,110)]
        self.assertEqual(capture(derive,rows),capture(derive_fast,rows))
    def test_invalid(self):
        for rows in [[(EPOCH,105,100)],[(EPOCH,True,100)],[(EPOCH+timedelta(seconds=1),100,101),(EPOCH,100,101)]]:
            with self.assertRaises(ValueError):
                capture(derive_fast,rows)
