import unittest
from types import SimpleNamespace as S
from autotrader.broker_probe import select_demo,select_symbol,instrument_report

class BrokerProbeTests(unittest.TestCase):
    def test_demo(self):
        a=S(ctidTraderAccountId=1,isLive=False)
        self.assertIs(select_demo([a],1),a)
    def test_live_rejected(self):
        with self.assertRaises(ValueError):
            select_demo([S(ctidTraderAccountId=1,isLive=True)],1)
    def test_missing_account(self):
        with self.assertRaises(ValueError):
            select_demo([],1)
    def test_symbol(self):
        self.assertEqual(select_symbol([S(symbolName="EURUSD",enabled=True,symbolId=2)],"EURUSD"),2)
    def test_disabled(self):
        with self.assertRaises(ValueError):
            select_symbol([S(symbolName="EURUSD",enabled=False,symbolId=2)],"EURUSD")
    def test_metadata(self):
        s=S(symbolId=2,digits=5,pipPosition=4,minVolume=100000,maxVolume=1000000,stepVolume=100000)
        self.assertEqual(instrument_report(s)["minVolume"],100000)
        s.stepVolume=0
        with self.assertRaises(ValueError):
            instrument_report(s)
