import unittest
from pathlib import Path
from dataclasses import asdict
from autotrader.walk_forward import folds,choose,cash,evaluate,keys,START,END
from autotrader.tick_execution import Costs

class WalkForwardTests(unittest.TestCase):
    def test_windows(self):
        seq=keys(START,END)
        w=list(folds(seq))
        self.assertEqual(len(w[0][0]),24)
        self.assertEqual(len(w[0][1]),6)
        self.assertTrue(all(max(a)<min(b) for a,b in w))
        flat=[k for _,b in w for k in b]
        self.assertEqual(len(flat),len(set(flat)))
    def test_cash_tie(self):
        self.assertEqual(choose({k:[cash()] for k in ("cash","baseline","regime")})[0],"cash")
    def test_selection_causal(self):
        seq=keys(START,END)[:3]
        calls=[]
        def runner(w,c,costs,regime_filter):
            k=str(w)
            calls.append(k)
            x=cash()
            x["marked_points"]=5 if not regime_filter else -5
            if k.endswith(seq[2]):
                x["marked_points"]=-100
            return {"start":k[-7:].replace("/","-")+"-01","costs":asdict(costs),"tick_sha256":k,"candle_sha256":k,"result":x}
        r=evaluate(Path("."),Path("."),seq,train=2,test=1,runner=runner)
        self.assertEqual(r["folds"][0]["selected"],"baseline")
        self.assertEqual(r["out_of_sample"]["marked_points"],-100)
        self.assertFalse(r["holdout"]["executed"])
        self.assertFalse(r["research_accepted"])
    def test_gap_rejected(self):
        seq=keys(START,END)
        with self.assertRaises(ValueError):
            evaluate(Path("."),Path("."),[seq[0],seq[2]],train=1,test=1)
    def test_reverse_rejected(self):
        with self.assertRaises(ValueError):
            list(folds(["2020/02","2020/01"],1,1))
