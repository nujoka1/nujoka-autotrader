import tempfile
import unittest
from datetime import date
from pathlib import Path
from autotrader.incremental_scheduler import Scheduler
from autotrader.candle_store import PERIODS

class SchedulerTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.roots=[Path(d.name)/x for x in ("raw","w","c","out")]
        self.calls=[]
        self.t=[0]
        for month in ("2016/12","2017/01"):
            for root in self.roots[:3]:
                (root/month).mkdir(parents=True)
            for root,name in ((self.roots[0],"ticks.csv"),(self.roots[0],"manifest.json"),
                              (self.roots[1],"ticks.parquet"),(self.roots[1],"manifest.json"),
                              (self.roots[2],"manifest.json")):
                (root/month/name).write_text("{}")
            for n in PERIODS:
                for side in ("bid","ask","mid"):
                    (self.roots[2]/month/f"{n}_{side}.csv").write_text("fixture")
    def worker(self,first,end,*roots,**kw):
        self.calls.append(first)
        p=roots[3]/(first.strftime("%Y-%m")+".json")
        if p.exists():
            return 0
        p.write_text("{}")
        return 1
    def scheduler(self,**kw):
        return Scheduler(date(2016,12,1),date(2017,2,1),*self.roots,
                         worker=self.worker,clock=lambda:self.t[0],audit_seconds=60,**kw)
    def test_incremental_and_periodic_audit(self):
        s=self.scheduler()
        for expected in (1,1,0,0):
            self.assertEqual(s.cycle(lambda _:None),expected)
        self.assertEqual(len(self.calls),2)
        self.t[0]=61
        self.assertEqual(s.cycle(lambda _:None),0)
        self.assertEqual(s.cycle(lambda _:None),0)
        self.assertEqual(len(self.calls),4)
    def test_restart_reaudits(self):
        s=self.scheduler()
        s.cycle(lambda _:None)
        s=self.scheduler()
        self.assertEqual(s.cycle(lambda _:None),0)
        self.assertEqual(s.cycle(lambda _:None),1)
    def test_modified_artifact_blocks(self):
        s=self.scheduler()
        s.cycle(lambda _:None)
        (self.roots[0]/"2016/12/ticks.csv").write_text("changed")
        with self.assertRaisesRegex(ValueError,"metadata changed"):
            s.cycle(lambda _:None)
    def test_report_tampering_on_restart(self):
        s=self.scheduler()
        s.cycle(lambda _:None)
        (self.roots[3]/"2016-12.json").write_text("changed")
        with self.assertRaisesRegex(ValueError,"checksum changed"):
            self.scheduler().cycle(lambda _:None)
    def test_changed_config_blocks(self):
        s=self.scheduler()
        s.cycle(lambda _:None)
        with self.assertRaisesRegex(ValueError,"configuration changed"):
            self.scheduler(experiment=True)
    def test_legacy_report_blocks(self):
        self.roots[3].mkdir()
        (self.roots[3]/"2016-12.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"legacy reports"):
            self.scheduler()
