import json
import sqlite3
import tempfile
import unittest
from dataclasses import asdict
from datetime import date
from pathlib import Path

from autotrader.candle_store import PERIODS
from autotrader.experiment_registry import NAME, list_records, register, sha256
from autotrader.experiments import configs, summary
from autotrader.incremental_scheduler import Scheduler


def report(month="2016-12", end="2016-12-31"):
    evidence = {"protocol": "processing_v1", "month": month.replace("-", "/"),
                "experiment": True, "ticks": 30, "raw_sha256": "a" * 64,
                "tick_sha256": "b" * 64, "candle_manifest_sha256": "c" * 64,
                "research_accepted": False, "calendar_reconciled": False}
    items = {}
    for candidate, (lookback, stop, target, costs, regime, direction) in configs().items():
        items[candidate] = {
            "strategy": "m15_mid_breakout_regime_v1" if regime else "m15_mid_breakout_v1",
            "lookback": lookback, "stop_points": stop, "target_points": target,
            "costs": asdict(costs), "regime_filter": regime, "direction": direction,
            "start": month + "-01", "end_inclusive": end, "ticks": evidence["ticks"],
            "tick_sha256": evidence["tick_sha256"], "candle_sha256": "d" * 64,
            "research_accepted": False, "calendar_reconciled": False, "capital_accounting": False,
            "result": {"trades": [{"net_points": 7}, {"net_points": -3}], "marked_points": 4,
                       "max_marked_drawdown_points": 3, "open_position": None},
        }
    return {"evidence": evidence, "reports": items,
            "summary": {key: summary(item) for key, item in items.items()}}


class RegistryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / NAME
        self.first = self.root / "2016-12.json"
        self.first.write_text(json.dumps(report()))

    def add(self, path=None, implementation="e" * 64, **kwargs):
        path = path or self.first
        return register(path, path.stem, implementation, sha256(path.read_bytes()), **kwargs)

    def test_idempotent_with_stable_experiment_ids_and_distinct_run_ids(self):
        second = self.root / "2017-01.json"
        second.write_text(json.dumps(report(second.stem, "2017-01-31")))
        self.assertEqual(self.add(), 5)
        self.assertEqual(self.add(), 0)
        self.assertEqual(self.add(audit=True), 0)
        self.assertEqual(self.add(second), 5)
        rows = list_records(self.db)
        self.assertEqual(len({r["experiment_id"] for r in rows}), 5)
        self.assertEqual(len({r["run_id"] for r in rows}), 10)
        self.assertTrue(all(r["validation_stage"] == "development" and
                            not r["research_accepted"] and r["metrics"]["net_points"] == 4
                            for r in rows))

    def test_changed_implementation_or_report_does_not_overwrite(self):
        self.add()
        before = list_records(self.db)
        with self.assertRaisesRegex(ValueError, "registry mismatch"):
            self.add(implementation="f" * 64)
        self.first.write_text(self.first.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "registry mismatch"):
            self.add()
        self.assertEqual(list_records(self.db), before)

    def test_malformed_evidence_is_rejected_before_db_creation(self):
        for change in ("missing", "cost", "summary", "period", "tick"):
            bad = report()
            item = bad["reports"]["EXP-001"]
            if change == "missing":
                del bad["reports"]["EXP-001"]
            if change == "cost":
                item["costs"]["latency_ms"] += 1
            if change == "summary":
                bad["summary"]["EXP-001"]["net_points"] = 999
            if change == "period":
                item["end_inclusive"] = "2016-12-30"
            if change == "tick":
                item["tick_sha256"] = "0" * 64
            with self.subTest(change=change):
                self.first.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    self.add()
                self.assertFalse(self.db.exists())

    def test_receipt_digest_required_and_readonly_missing_does_not_create_db(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            register(self.first, self.first.stem, "e" * 64, "0" * 64)
        with self.assertRaises(sqlite3.OperationalError):
            self.add(audit=True)
        with self.assertRaises(sqlite3.OperationalError):
            list_records(self.db)
        self.assertFalse(self.db.exists())

    def test_partial_month_does_not_get_repaired_silently(self):
        self.add()
        with sqlite3.connect(self.db) as conn:
            conn.execute("DELETE FROM runs WHERE candidate = 'EXP-002'")
        for audit in (True, False):
            with self.assertRaisesRegex(ValueError, "registry mismatch"):
                self.add(audit=audit)
        self.assertEqual(len(list_records(self.db)), 4)

    def test_failed_batch_rolls_back_all_inserts(self):
        self.add()
        second = self.root / "2017-01.json"
        second.write_text(json.dumps(report(second.stem, "2017-01-31")))
        with sqlite3.connect(self.db) as conn:
            conn.execute("""CREATE TRIGGER reject_run BEFORE INSERT ON runs
                WHEN NEW.candidate = 'EXP-002' BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(second)
        self.assertEqual({r["month"] for r in list_records(self.db)}, {self.first.stem})

    def test_scheduler_registers_and_restart_audits(self):
        roots = [self.root / name for name in ("raw", "warehouse", "candles", "out")]
        raw, warehouse, candles, out = roots
        for root in roots[:3]:
            (root / "2016/12").mkdir(parents=True)
        for root, names in ((raw, ("ticks.csv", "manifest.json")),
                            (warehouse, ("ticks.parquet", "manifest.json")),
                            (candles, ("manifest.json",) + tuple(
                                f"{n}_{side}.csv" for n in PERIODS for side in ("bid", "ask", "mid")))):
            for name in names:
                (root / "2016/12" / name).write_text("fixture")

        def worker(first, end, *paths, **kwargs):
            path = paths[-1] / "2016-12.json"
            if path.exists():
                return 0
            path.write_text(json.dumps(report()))
            return 1

        def scheduler():
            return Scheduler(date(2016, 12, 1), date(2017, 1, 1), *roots,
                             experiment=True, worker=worker)

        self.assertEqual(scheduler().cycle(lambda _: None), 1)
        self.assertEqual(scheduler().cycle(lambda _: None), 0)
        self.assertEqual(len(list_records(out / NAME)), 5)
        with sqlite3.connect(out / NAME) as conn:
            conn.execute("UPDATE runs SET record = '{}' WHERE candidate = 'EXP-001'")
        with self.assertRaisesRegex(ValueError, "registry mismatch"):
            scheduler().cycle(lambda _: None)


if __name__ == "__main__":
    unittest.main()
