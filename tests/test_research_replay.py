import unittest
from autotrader.research_replay import signals
P=900000

def bar(i,c):
    return (i*P,c,c,c,c,1)

class ResearchReplayTests(unittest.TestCase):
    def test_signal_only_after_close(self):
        result=list(signals([bar(0,100),bar(1,101),bar(2,102)],2))
        self.assertEqual(len(result),1)
        self.assertEqual((result[0].ms,result[0].side),(3*P,1))
    def test_gap_resets(self):
        self.assertEqual(list(signals([bar(0,100),bar(1,101),bar(3,102)],2)),[])
    def test_short(self):
        result=list(signals([bar(0,102),bar(1,101),bar(2,100)],2))
        self.assertEqual(result[0].side,-1)
    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            list(signals([bar(0,100),bar(0,101)],2))
    def test_no_lookahead(self):
        prefix=[bar(0,100),bar(1,101),bar(2,102)]
        self.assertEqual(list(signals(prefix,2)),list(signals(prefix+[bar(3,999)],2))[:1])
