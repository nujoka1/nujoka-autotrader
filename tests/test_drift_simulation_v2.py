import unittest
from unittest.mock import patch
from autotrader.drift_simulation_v2 import generate

class SimulationV2Tests(unittest.TestCase):
    def test_reproducibility(self):
        for i in range(5):
            a=generate("calibration",i,0)
            self.assertEqual(a,generate("calibration",i,0))
            self.assertEqual(tuple(map(len,a)),(500,200))
    def test_seed_isolation(self):
        a=generate("calibration",2,0)
        for args in (("evaluation",2,0),("calibration",2,1),("calibration",1,0)):
            b=generate(*args)
            self.assertNotEqual(a[0],b[0])
            self.assertNotEqual(a[1],b[1])
    def test_shift_boundaries(self):
        for i in range(5):
            ref,base=generate("calibration",i,7)
            for transient in (False,True):
                r,shifted=generate("calibration",i,7,.5,transient=transient)
                self.assertEqual(ref,r)
                self.assertEqual(shifted,tuple(x-.5 if j>=50 and (not transient or j<70) else x for j,x in enumerate(base)))
    def test_ar_boundary(self):
        class Constant:
            def __init__(self,value): self.value=value
            def gauss(self,*args): return self.value
        with patch("autotrader.drift_simulation_v2._rng",side_effect=[Constant(1),Constant(0)]):
            ref,mon=generate("calibration",2,0)
        self.assertAlmostEqual(mon[0],.6*ref[-1])
        self.assertAlmostEqual(mon[1],.6*mon[0])
    def test_invalid_inputs(self):
        for args in (("other",0,0),("calibration",True,0),("calibration",5,0),("calibration",0,-1),("calibration",0,10000),("calibration",0,0,True),("calibration",0,0,.3)):
            with self.assertRaises(ValueError):
                generate(*args)
