import unittest
import json
import hashlib
from autotrader.screen_cli import report

def fixture():
    return json.dumps({"symbolId":1,"period":"M_15","trendbars":[dict(timestamp=i*900000,open=100000+i*10,high=100002+i*10,low=99998+i*10,close=100000+i*10,volume=1) for i in range(50)]}).encode()

class ScreenCliTests(unittest.TestCase):
    def test_report(self):
        p=fixture()
        r=report(p,0,45000000)
        self.assertEqual(r["sha256"],hashlib.sha256(p).hexdigest())
        self.assertEqual(r["rows"],50)
        self.assertEqual(len(r["results"]),12)
    def test_golden_trend(self):
        r=report(fixture(),0,45000000)
        x=next(x for x in r["results"] if x["strategy"]=="trend" and x["cost_points"]==10)
        self.assertEqual(x["round_trips"],1)
        self.assertEqual(x["gross_points"],270)
        self.assertEqual(x["net_points"],260)
    def test_wrong_symbol(self):
        p=json.loads(fixture())
        p["symbolId"]=2
        with self.assertRaises(ValueError):
            report(json.dumps(p).encode(),0,45000000)
