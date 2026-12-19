import unittest
from fractions import Fraction
from math import comb
from autotrader.drift_comparator import rolling_alarms, diagnostics
from autotrader.drift_calibration import confidence_bounds, binomial_cdf

class ComparatorTests(unittest.TestCase):
    def test_full_window(self):
        self.assertEqual(rolling_alarms((-1.,)*200),{h:20 for h in (-.25,-.5,-.75,-1.)})
    def test_no_alarm(self):
        self.assertTrue(all(v is None for v in rolling_alarms((0.,)*200).values()))
    def test_invalid_path(self):
        for values in ((0.,)*19,(float("nan"),)*200):
            with self.assertRaises(ValueError):
                rolling_alarms(values)
    def test_split_boundary(self):
        with self.assertRaises(ValueError):
            diagnostics("evaluation",0)
    def test_exact_rational_cdf(self):
        for n,k,p in ((20,3,Fraction(1,5)),(100,10,Fraction(1,10)),(40,35,Fraction(9,10))):
            exact=sum(comb(n,j)*p**j*(1-p)**(n-j) for j in range(k+1))
            self.assertAlmostEqual(binomial_cdf(k,n,float(p)),float(exact),places=12)
    def test_interior_confidence(self):
        lo,hi=confidence_bounds(12,100)
        self.assertAlmostEqual(binomial_cdf(12,100,hi),.01,places=10)
        self.assertAlmostEqual(binomial_cdf(88,100,1-lo),.01,places=10)
        self.assertLess(lo,.12)
        self.assertGreater(hi,.12)
