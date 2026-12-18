import unittest
import tempfile
import json
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from dataclasses import replace
from autotrader.ml_baseline import Sample, PERIOD, HORIZON
from autotrader.ml_walk_forward import boundary, evaluate_samples, run
from autotrader.warehouse import sha


def month_samples(month):
    start = boundary(date.fromisoformat(month+"-01"))
    return [Sample(start+i*PERIOD, start+(i+HORIZON)*PERIOD,
                   (float(i%2), 0., 0., 0., 0.), i%2) for i in range(1, 9)]


class MLWalkForwardTests(unittest.TestCase):
    def setUp(self):
        self.start = date(2016,12,1)
        self.end = date(2017,4,1)
        self.rows = sum((month_samples(m) for m in ("2016-12","2017-01","2017-02","2017-03")), [])

    def evaluate(self, rows):
        return evaluate_samples(rows, self.start, self.end, train=2, test=1)

    def test_pooled_fold_metrics_and_flags(self):
        result = self.evaluate(self.rows)
        self.assertEqual(len(result["folds"]), 2)
        self.assertEqual(result["pooled_assessment"]["count"], 16)
        self.assertFalse(result["trade_execution_evaluated"])
        self.assertFalse(result["research_accepted"])
        self.assertEqual(sum(b["count"] for b in result["pooled_assessment"]["calibration_bins"]), 16)

    def test_future_test_labels_cannot_change_model(self):
        original = self.evaluate(self.rows)
        changed = [replace(r, y=1-r.y) if r.available_ms >= boundary(date(2017,3,1))
                   else r for r in self.rows]
        new = self.evaluate(changed)
        self.assertEqual(original["folds"][1]["model"], new["folds"][1]["model"])

    def test_purge_boundary_label(self):
        cut = boundary(date(2017,2,1))
        extra = Sample(cut-HORIZON*PERIOD, cut, (999.,0.,0.,0.,0.), 1)
        result = self.evaluate(sorted(self.rows+[extra], key=lambda r:r.available_ms))
        self.assertEqual(result["folds"][0]["purged_training_labels"], 1)
        self.assertEqual(result["folds"][0]["model"], self.evaluate(self.rows)["folds"][0]["model"])

    def test_invalid_sample_and_holdout(self):
        with self.assertRaises(ValueError):
            self.evaluate(self.rows+[self.rows[-1]])
        with self.assertRaises(ValueError):
            evaluate_samples(self.rows, self.start, date(2025,2,1))
        with self.assertRaises(ValueError):
            self.evaluate([replace(r,y=0) for r in self.rows])

    def test_actual_candle_loader_and_provenance(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for month, last in (("2016-12","2016-12-31"), ("2017-01","2017-01-31"),
                                ("2017-02","2017-02-28")):
                first = datetime.fromisoformat(month+"-01").replace(tzinfo=timezone.utc)
                directory = root/month.replace("-", "/")
                directory.mkdir(parents=True)
                path = directory/"15_mid.csv"
                lines = ["timestamp_utc,open_x2,high_x2,low_x2,close_x2,tick_count"]
                price = 200000
                for i in range(80):
                    price += 50 if (i//10)%2 == 0 else -50
                    stamp = first+timedelta(minutes=15*i)
                    lines.append(f"{stamp.isoformat()},{price},{price},{price},{price},1")
                path.write_text("\n".join(lines)+"\n")
                (directory/"manifest.json").write_text(json.dumps({
                    "start": month+"-01", "end_inclusive": last, "price_scale": 200000,
                    "outputs": {"15_mid.csv": sha(path)}}))
            result = run(root, self.start, date(2017,3,1), train=2, test=1)
            self.assertEqual(len(result["inputs"]), 3)
            self.assertGreater(result["pooled_assessment"]["count"], 0)
            with path.open("a") as out:
                out.write("corruption")
            with self.assertRaises(ValueError):
                run(root, self.start, date(2017,3,1), train=2, test=1)
