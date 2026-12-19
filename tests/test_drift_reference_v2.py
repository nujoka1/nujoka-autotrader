import unittest
from dataclasses import replace
from autotrader.drift_reference_v2 import estimate, standardize

class ReferenceV2Tests(unittest.TestCase):
    def setUp(self):
        self.ref=estimate((-1.,1.)*250)
    def test_exact_alternating(self):
        self.assertEqual(self.ref.mean,0)
        self.assertEqual(self.ref.marginal_scale,1)
        self.assertEqual(self.ref.phi,-.8)
        self.assertAlmostEqual(self.ref.long_run_scale,1/3)
        self.assertAlmostEqual(self.ref.residual_scale,.2)
    def test_boundary(self):
        result=standardize(self.ref,(1.,)*200,"B")
        self.assertAlmostEqual(result[0],9)
        self.assertAlmostEqual(result[1],9)
        result=standardize(self.ref,(-1.,)*200,"B")
        self.assertAlmostEqual(result[0],-1)
        self.assertAlmostEqual(result[1],-9)
    def test_frozen_transform(self):
        a=standardize(self.ref,(1.,)*200,"A")
        b=standardize(self.ref,(1.,)+(-2.,)*199,"A")
        self.assertEqual(a[0],b[0])
        self.assertAlmostEqual(a[0],3)
        self.assertFalse(self.ref.trading_authorized)
    def test_bad_reference(self):
        for values in ((0.,)*500,(1.,)*499,(float("nan"),)*500,(10**1000,)*500,(True,)*500):
            with self.assertRaises(ValueError):
                estimate(values)
    def test_invalid_parameters(self):
        for changes in ({"phi":1.},{"residual_scale":0.},{"long_run_scale":1.},{"mean":float("inf")}):
            with self.assertRaises(ValueError):
                replace(self.ref,**changes)
    def test_bad_monitoring(self):
        for values in ((1.,)*199,(float("inf"),)*200,(10**1000,)*200):
            with self.assertRaises(ValueError):
                standardize(self.ref,values,"A")
