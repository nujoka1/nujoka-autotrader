import unittest
from autotrader.execution_intent import ExecutionIntent
from autotrader.execution_events import Exposure, ExecutionEvent, reduce_event

class LateFillTests(unittest.TestCase):
    def setUp(self):
        self.intent=ExecutionIntent("a"*64,"candidate","EURUSD",1,1000,100)
    def event(self,state,kind,units=0):
        return reduce_event(state,ExecutionEvent(kind,self.intent.intent_id,kind,units))
    def test_late_entry_while_closing(self):
        s=self.event(Exposure(self.intent),"fill",600)
        s=self.event(s,"close_request")
        s=self.event(s,"fill",400)
        self.assertEqual((s.open_units,s.state,s.halted),(1000,"unknown",True))
    def test_late_entry_and_close_while_unknown(self):
        s=self.event(Exposure(self.intent),"unknown")
        s=self.event(s,"fill",600)
        s=self.event(s,"close_fill",600)
        self.assertEqual((s.open_units,s.state,s.halted),(0,"unknown",True))
        self.assertFalse(s.trading_authorized)
    def test_unknown_blocks_new_close_request(self):
        s=self.event(Exposure(self.intent),"unknown")
        with self.assertRaises(ValueError):
            self.event(s,"close_request")
    def test_overfill_requires_reconciliation(self):
        s=self.event(Exposure(self.intent),"unknown")
        s=self.event(s,"fill",600)
        s=self.event(s,"fill",500)
        self.assertEqual((s.open_units,s.state,s.halted),(1100,"unknown",True))
    def test_fill_after_rejection(self):
        s=self.event(Exposure(self.intent),"reject")
        s=self.event(s,"fill",100)
        self.assertEqual((s.open_units,s.state,s.halted),(100,"unknown",True))
    def test_fill_after_closed(self):
        s=Exposure(self.intent,filled=600,closed=600,state="closed",halted=True)
        s=self.event(s,"fill",100)
        self.assertEqual((s.open_units,s.state,s.halted),(100,"unknown",True))
