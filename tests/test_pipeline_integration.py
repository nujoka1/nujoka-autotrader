"""Synthetic integration fixture only; never counts as real market evidence."""
import csv
import importlib.util
import json
import os
import tempfile
import unittest
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch
from autotrader.qdm_bulk import validate
from autotrader.warehouse import convert
from autotrader.candle_store import build
from autotrader.research_replay import run,run_many,millis,candle_rows
from autotrader.tick_execution import Tick,Costs
from autotrader.shadow_runtime import run as shadow
from autotrader.execution_ledger import Ledger
from autotrader.experiment_registry import NAME, list_records, sha256
from autotrader.incremental_scheduler import Scheduler

class PipelineIntegration(unittest.TestCase):
    def setUp(self):
        if importlib.util.find_spec("pyarrow") is None:
            if os.environ.get("REQUIRE_WAREHOUSE")=="1":
                self.fail("required pyarrow missing")
            self.skipTest("optional pyarrow unavailable")
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.raw=self.root/"raw"
        self.raw.mkdir()
        self.start=date(2016,12,1)
        self.stop=date(2016,12,31)
        self.t0=datetime(2016,12,1,tzinfo=timezone.utc)
        self.ticks=[]
        for i in range(3):
            self.ticks.append((self.t0+timedelta(minutes=15*i),105000+i*10,105001+i*10))
        for ms,b in [(100,105030),(200,105300),(400,105300)]:
            self.ticks.append((self.t0+timedelta(minutes=45,milliseconds=ms),b,b+1))
        source=self.raw/"ticks.csv"
        with source.open("w",newline="") as f:
            w=csv.writer(f)
            w.writerow(["DateTime","Bid","Ask","Volume"])
            for t,b,a in self.ticks:
                w.writerow([t.strftime("%Y%m%d %H:%M:%S.%f")[:-3],str(D(b)/100000),str(D(a)/100000),100])
        (self.raw/"manifest.json").write_text(json.dumps({"start":str(self.start),"end_inclusive":str(self.stop),"validation":validate(source,self.start,self.stop)}))
        self.w=self.root/"warehouse"
        self.c=self.root/"candles"
        with patch("autotrader.warehouse.shutil.disk_usage",return_value=type("Usage",(),{"free":200*1024**3})()):
            self.assertEqual(convert(self.raw,self.w,self.start,self.stop,True),"converted")
        self.assertEqual(build(self.w,self.c,self.start,self.stop),"derived_unreconciled")
    def test_full_pipeline(self):
        rows=list(candle_rows(self.c/"15_mid.csv"))
        self.assertEqual(len(rows),4)
        self.assertEqual(sum(x[-1] for x in rows),6)
        self.assertEqual(rows[-1][1:5],(210061,210601,210061,210601))
        report=run(self.w,self.c,lookback=2)
        self.assertEqual(report["ticks"],6)
        self.assertEqual(len(report["result"]["trades"]),1)
        self.assertEqual(report["result"]["trades"][0]["net_points"],262)
        self.assertFalse(report["research_accepted"])
        self.assertFalse(report["calendar_reconciled"])
        with Ledger(self.root/"paper.sqlite") as ledger:
            result=shadow((Tick(millis(t),b,a) for t,b,a in self.ticks),ledger,initial=D(10000),minimum=D(100),step=D(100),lookback=2)
            self.assertEqual(result["closed"],1)
            self.assertGreater(D(result["balance"]),D(10000))
            self.assertTrue(ledger.halted())
    def test_scheduler_registers_actual_synthetic_replay(self):
        raw, warehouse, candles, out = (self.root / name for name in
                                        ("raw-months", "warehouse-months", "candle-months", "reports"))
        for source, root in ((self.raw, raw), (self.w, warehouse), (self.c, candles)):
            (root / "2016").mkdir(parents=True)
            source.rename(root / "2016/12")

        def scheduler():
            return Scheduler(self.start, date(2017,1,1), raw, warehouse, candles, out,
                             experiment=True)

        usage = type("Usage", (), {"free": 200*1024**3})()
        with patch("autotrader.process_history.shutil.disk_usage", return_value=usage):
            self.assertEqual(scheduler().cycle(lambda _: None), 1)
            published = (out / "2016-12.json").read_bytes()
            self.assertEqual(scheduler().cycle(lambda _: None), 0)
            self.assertEqual((out / "2016-12.json").read_bytes(), published)

        records = list_records(out / NAME)
        self.assertEqual(len(records), 5)
        self.assertTrue(all(r["report_sha256"] == sha256(published)
                            and r["dataset"]["ticks"] == 6
                            and not r["research_accepted"] for r in records))

    def test_spread_replays_actual_warehouse_quotes(self):
        costs = Costs(max_spread_points=10)
        spec = (2, 100, 200, costs, False, 0)
        reports = run_many(self.w, self.c, {"base": spec, "wide": spec},
                           extra_spread_points={"base": 0, "wide": 10})
        self.assertEqual(len(reports["base"]["result"]["trades"]), 1)
        self.assertEqual(len(reports["wide"]["result"]["trades"]), 0)
        self.assertEqual(reports["wide"]["extra_spread_points"], 10)
        self.assertEqual(reports["base"]["tick_sha256"], reports["wide"]["tick_sha256"])

    def test_full_stress_matrix(self):
        from autotrader.execution_stress import run as stress
        result = stress(self.w, self.c, self.start)
        self.assertEqual(len(result["reports"]), 24)
        self.assertFalse(result["research_accepted"])
        self.assertEqual(result["reports"]["EXP-002/COMMISSION"]["costs"]["commission_points"], 13)
        self.assertTrue(all(r["ticks"] == 6 for r in result["reports"].values()))

    def test_regime_attribution_stress_pipeline(self):
        from autotrader.regime_analysis import run as analyze
        result = analyze(self.w, self.c, self.start)
        attribution = result["regime_attribution"]
        self.assertEqual(len(attribution["candidates"]), 24)
        self.assertEqual(attribution["observed_candle_close_counts"], {"unknown/unknown": 4})
        self.assertFalse(result["research_accepted"])
        self.assertTrue(all(x["total"]["closed_trades"] == 0 for x in
                            attribution["candidates"].values()))

    def test_robustness_shared_warehouse_pass(self):
        from autotrader.robustness import run_month
        result = run_month(self.w, self.c, self.start)
        self.assertEqual(len(result["reports"]), 28)
        self.assertFalse(result["research_accepted"])
        self.assertTrue(all(item["ticks"] == 6 for item in result["reports"].values()))

    def test_tampered_candles_rejected(self):
        with (self.c/"15_mid.csv").open("a") as f:
            f.write("corrupt\n")
        with self.assertRaises(ValueError):
            run(self.w,self.c,lookback=2)
    def test_tampered_warehouse_rejected(self):
        with (self.w/"ticks.parquet").open("ab") as f:
            f.write(b"corrupt")
        with self.assertRaises(ValueError):
            run(self.w,self.c,lookback=2)

