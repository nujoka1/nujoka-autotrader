import unittest
from unittest.mock import patch
from autotrader.drift_calibration_v2 import CANDIDATES, THRESHOLDS, alarms, calibrate

class CalibrationV2Tests(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(len(CANDIDATES),28)
        self.assertEqual(len(set(CANDIDATES)),28)
        self.assertEqual(CANDIDATES[0],("A",.25,4))
    def test_alarm_parity(self):
        values=(-1.,)*30+(1.,)*170
        for k in (.25,.5):
            expected={}
            for h in THRESHOLDS:
                score=0.
                expected[h]=None
                for i,z in enumerate(values,1):
                    score=max(0.,score-z-k)
                    if score>=h:
                        expected[h]=i
                        break
            self.assertEqual(alarms(values,k),expected)
    def test_no_alarm(self):
        self.assertEqual(alarms((0.,)*200,.25),dict.fromkeys(THRESHOLDS))
    @patch("autotrader.drift_calibration_v2.PATHS",2)
    @patch("autotrader.drift_calibration_v2.summarize",return_value={"passes":True})
    def test_selection_order(self,summary):
        result=calibrate()
        self.assertEqual(len(result["rows"]),280)
        self.assertEqual(result["selected_candidate"],["A",.25,4])
        self.assertFalse(result["trading_authorized"])
    @patch("autotrader.drift_calibration_v2.PATHS",1)
    @patch("autotrader.drift_calibration_v2.estimate",side_effect=ValueError("invalid"))
    def test_invalid_blocks(self,estimator):
        result=calibrate()
        self.assertEqual(len(result["invalid"]),10)
        self.assertIsNone(result["selected_candidate"])
        self.assertFalse(result["trading_authorized"])
    @patch("autotrader.drift_calibration_v2.PATHS",1)
    @patch("autotrader.drift_calibration_v2.summarize",return_value={"passes":False})
    def test_no_eligible(self,summary):
        self.assertIsNone(calibrate()["selected_candidate"])
