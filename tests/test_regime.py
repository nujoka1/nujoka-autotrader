import unittest
from autotrader.regime import RegimeClassifier,PERIOD
from autotrader.research_replay import signals

def bars(values):
    return [(i*PERIOD,c,c,c,c,1) for i,c in enumerate(values)]

class RegimeTests(unittest.TestCase):
    def classify(self,values):
        r=RegimeClassifier()
        return [r.update(*b) for b in bars(values)]
    def test_bull(self):
        a=self.classify(range(1000,1061))
        self.assertEqual(a[:60],["unknown"]*60)
        self.assertEqual(a[-1],"bull")
    def test_bear(self):
        self.assertEqual(self.classify(range(1060,999,-1))[-1],"bear")
    def test_range(self):
        self.assertEqual(self.classify([1000+i%2 for i in range(61)])[-1],"range")
    def test_volatility(self):
        self.assertEqual(self.classify(list(range(1000,1041))+[1040+10*i for i in range(1,21)])[-1],"high_volatility")
    def test_gap(self):
        r=RegimeClassifier()
        for b in bars(range(1000,1061)):
            r.update(*b)
        self.assertEqual(r.update(62*PERIOD,1062,1062,1062,1062,1),"unknown")
    def test_filter_warmup(self):
        b=bars(range(1000,1061))
        filtered=list(signals(b,20,regime_filter=True))
        self.assertEqual(len(filtered),1)
        self.assertEqual(filtered[0].ms,61*PERIOD)
        self.assertEqual(len(list(signals(b,20))),41)
    def test_prefix(self):
        a=list(range(1000,1061))
        self.assertEqual(self.classify(a),self.classify(a+[5000])[:-1])
