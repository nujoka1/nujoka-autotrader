import unittest
from autotrader.volatility_screen import screen

def rows(n,step=0):
    return [dict(timestamp=i*900000,open=100000+i*step,high=100002+i*step,low=99998+i*step,close=100000+i*step,volume=1) for i in range(n)]

class VolatilityTests(unittest.TestCase):
    def test_warmup(self):
        for n in (1,21,23):
            self.assertTrue(all(r.round_trips==0 for r in screen(rows(n),0,n*900000)))
    def test_flat(self):
        self.assertTrue(all(r.net_points==0 for r in screen(rows(50),0,50*900000)))
    def test_cost_identity(self):
        reports=screen(rows(50,10),0,50*900000)
        self.assertTrue(any(r.round_trips for r in reports))
        for r in reports:
            self.assertEqual(r.net_points,r.gross_points-r.round_trips*r.cost_points)
    def test_invalid_gap(self):
        q=rows(30)
        del q[5]
        with self.assertRaises(ValueError):
            screen(q,0,30*900000)
