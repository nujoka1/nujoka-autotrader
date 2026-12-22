import subprocess
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from autotrader import qdm_bulk, qdm_context, qdm_progress
from test_qdm_license_retry import START, END, STOP, REGISTRY, CSV, LICENSE_ERROR


class ProgressTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        (self.base / "data/raw/dukascopy/EURUSD").mkdir(parents=True)
        self.qdm = self.base / "qdmcli"
        self.qdm.touch()
        self.journals = self.base / "data/context/progress"

    def invoke(self, qdm, args, log):
        if args[1] == "action=export":
            path = next(a.split("=", 1)[1] for a in args if a.startswith("outputdir="))
            (Path(path) / "GBPUSD-TICK.csv").write_text(CSV)

    def run_context(self):
        qdm_context.run(self.qdm, self.base, ["GBPUSD"], START, END, journal_progress=True)

    def test_success_and_reuse_have_distinct_runs(self):
        with patch.object(qdm_context.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, REGISTRY)), \
                patch.object(qdm_bulk.shutil, "disk_usage", return_value=type("Disk", (), {"free": 200*1024**3})()), \
                patch.object(qdm_bulk, "invoke", side_effect=self.invoke) as proc:
            self.run_context()
            self.run_context()
            self.assertEqual(proc.call_count, 2)
        runs = [qdm_progress.inspect(p) for p in self.journals.glob("*.sqlite")]
        self.assertEqual(len(runs), 2)
        sequences = [tuple(e["event"] for e in r["events"]) for r in runs]
        self.assertIn(("run_started", "registry_started", "registry_verified",
                       "partition_started", "update_started", "update_completed",
                       "export_started", "export_completed", "validated", "published",
                       "partition_completed", "run_completed"), sequences)
        self.assertIn(("run_started", "registry_started", "registry_verified",
                       "partition_started", "reused", "partition_completed",
                       "run_completed"), sequences)
        self.assertTrue(all(r["status"] == "completed" and not r["cache_reuse_authorized"] for r in runs))

    def test_registry_retry_exhaustion_persists_failure(self):
        error = subprocess.CalledProcessError(1, ["qdm"], output=LICENSE_ERROR)
        with patch.object(qdm_context.subprocess, "run", side_effect=error), \
                patch.object(qdm_bulk, "sleep"):
            with self.assertRaises(qdm_bulk.QdmFailure):
                self.run_context()
        r = qdm_progress.inspect(next(self.journals.glob("*.sqlite")))
        self.assertEqual(r["status"], "failed")
        self.assertEqual([e["event"] for e in r["events"]],
                         ["run_started", "registry_started", "run_failed"])
        self.assertEqual(r["events"][-1]["detail"], "QdmFailure")

    def test_export_failure_leaves_update_receipt_but_no_cache_authority(self):
        def fail(qdm, args, log):
            if args[1] == "action=export":
                raise qdm_bulk.QdmFailure("not published")
        with patch.object(qdm_context.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, REGISTRY)), \
                patch.object(qdm_bulk.shutil, "disk_usage", return_value=type("Disk", (), {"free": 200*1024**3})()), \
                patch.object(qdm_bulk, "invoke", side_effect=fail):
            with self.assertRaises(qdm_bulk.QdmFailure):
                self.run_context()
        r = qdm_progress.inspect(next(self.journals.glob("*.sqlite")))
        self.assertEqual(r["status"], "failed")
        self.assertEqual([e["event"] for e in r["events"]][-3:],
                         ["update_completed", "export_started", "run_failed"])
        self.assertFalse(r["cache_reuse_authorized"])
        self.assertEqual(r["events"][-1]["symbol"], "GBPUSD")

    def test_journal_failure_before_qdm_stops_run(self):
        with patch.object(qdm_progress.ProgressJournal, "record", side_effect=OSError("injected")), \
                patch.object(qdm_context.subprocess, "run") as proc:
            with self.assertRaises(OSError):
                self.run_context()
            proc.assert_not_called()

    def test_no_terminal_receipt_is_not_completed(self):
        self.journals.mkdir(parents=True)
        j = qdm_progress.ProgressJournal(self.journals, [("GBPUSD", START, STOP)])
        j.record("run_started")
        j.close()
        self.assertEqual(qdm_progress.inspect(j.path)["status"], "incomplete_or_running")

    def test_terminal_receipt_missing_partitions_rejected(self):
        self.journals.mkdir(parents=True)
        j = qdm_progress.ProgressJournal(self.journals, [("GBPUSD", START, STOP)])
        j.record("run_started")
        j.record("run_completed")
        j.close()
        with self.assertRaises(ValueError):
            qdm_progress.inspect(j.path)
