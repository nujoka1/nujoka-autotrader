import unittest
from autotrader.execution_intent import ExecutionIntent
from autotrader.execution_events import Exposure

class ExposureInvariantTests(unittest.TestCase):
    def setUp(self):
        self.intent=ExecutionIntent("a"*64,"candidate","EURUSD",1,1000,100)
    def test_unfilled_states(self):
        for state in ("pending","rejected"):
            with self.assertRaises(ValueError):
                Exposure(self.intent,filled=1,state=state)
    def test_closed_with_exposure(self):
        with self.assertRaises(ValueError):
            Exposure(self.intent,filled=1,state="closed")
    def test_unsafe_states_require_halt(self):
        for state in ("open_unprotected","closing","unknown"):
            with self.assertRaises(ValueError):
                Exposure(self.intent,state=state)
    def test_protection_identity(self):
        with self.assertRaises(ValueError):
            Exposure(self.intent,filled=10,protected=5,state="unknown",halted=True)
        with self.assertRaises(ValueError):
            Exposure(self.intent,state="unknown",halted=True,stop_id="orphan")
    def test_unknown_zero_is_not_closed(self):
        s=Exposure(self.intent,filled=10,closed=10,state="unknown",halted=True)
        self.assertEqual(s.open_units,0)
        self.assertEqual(s.state,"unknown")
        self.assertFalse(s.trading_authorized)
