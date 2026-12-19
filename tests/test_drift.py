import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from fractions import Fraction
from autotrader.drift_detector import Reference, ReturnObservation, DriftState, advance, rolling_mean
from autotrader.drift_simulation import path, manifest_sha256
from autotrader.drift_calibration import first_alarms, confidence_bounds
from autotrader.drift_evaluation import summarize
from autotrader.drift_persistence import initialize, append, recover, checkpoint

class DriftTests(unittest.TestCase):
    def setUp(self):
        self.ref=Reference(Decimal("0"),Decimal("1"),"a"*64,4)
    def obs(self,i,value="-1.25"):
        return ReturnObservation("trade-"+str(i),i,i,Decimal(value),True)
    def test_alarm_latched(self):
        state=DriftState(self.ref)
        for i in range(1,5):
            state=advance(state,self.obs(i),i)
        self.assertEqual(state.cusum,Fraction(4))
        self.assertEqual(state.first_alarm,4)
        state=advance(state,self.obs(5,"10"),5)
        self.assertEqual(state.cusum,0)
        self.assertEqual(state.first_alarm,4)
        self.assertFalse(state.trading_authorized)
    def test_future_and_gap(self):
        with self.assertRaises(ValueError):
            advance(DriftState(self.ref),self.obs(1),0)
        state=advance(DriftState(self.ref),self.obs(1),1)
        with self.assertRaises(ValueError):
            advance(state,self.obs(3),3)
    def test_rolling(self):
        state=DriftState(self.ref)
        for i in range(1,21):
            state=advance(state,self.obs(i,"-.5"),i)
        self.assertEqual(rolling_mean(state),Fraction(-1,2))
    def test_simulation(self):
        a=path("calibration",0,0)
        self.assertEqual(a,path("calibration",0,0))
        self.assertNotEqual(a,path("evaluation",0,0))
        b=path("calibration",0,0,.5,transient=True)
        self.assertEqual(a[:50],b[:50])
        self.assertEqual(a[70:],b[70:])
        self.assertAlmostEqual(a[50]-b[50],.5)
        self.assertEqual(len(manifest_sha256()),64)
    def test_threshold_parity(self):
        self.assertEqual(first_alarms((-1.25,)*200),{h:h for h in (4,6,8,10,12)})
    def test_confidence_endpoints(self):
        lo,hi=confidence_bounds(0,100)
        self.assertEqual(lo,0)
        self.assertAlmostEqual(hi,1-.01**.01,places=12)
        lo,hi=confidence_bounds(100,100)
        self.assertAlmostEqual(lo,.01**.01,places=12)
        self.assertEqual(hi,1)
    def test_detection_accounting(self):
        result=summarize((50,)*1000+(51,)*8000+(None,)*1000,shifted=True)
        self.assertEqual(result["eligible"],9000)
        self.assertEqual(result["detected_within_50"],8000)
        self.assertEqual(result["censored_at_50"],1000)
    def test_recovery_and_truncation(self):
        with tempfile.TemporaryDirectory() as directory:
            initialize(directory,self.ref)
            for i in range(1,5):
                append(directory,self.ref,self.obs(i),i)
            saved=checkpoint(directory,self.ref)
            self.assertEqual(recover(directory,self.ref,expected_checkpoint=saved).first_alarm,4)
            Path(directory,"return-00004.json").unlink()
            with self.assertRaises(ValueError):
                recover(directory,self.ref,expected_checkpoint=saved)
    def test_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            initialize(directory,self.ref)
            append(directory,self.ref,self.obs(1),1)
            self.assertEqual(append(directory,self.ref,self.obs(1),1)[1],"duplicate")
            with self.assertRaises(ValueError):
                append(directory,self.ref,self.obs(1,"0"),1)
            with self.assertRaises(ValueError):
                append(directory,self.ref,self.obs(1),0)
