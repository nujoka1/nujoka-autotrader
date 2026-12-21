"""Synthetic scheduler/report admission; never access historical market data."""
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader import history_service, incremental_scheduler, process_history
from autotrader.development_boundary import guard_root
from autotrader.experiment_registry import NAME


class SchedulerPathAdmissionTests(unittest.TestCase):
    start = date(2016, 12, 1)
    end = date(2017, 1, 1)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.roots = [self.root/name for name in ("raw", "warehouse", "candles", "reports")]
        for root in self.roots:
            root.mkdir()

    def process(self, roots=None):
        return process_history.process(self.start, self.end, *(roots or self.roots),
                                       utc_confirmed=True, emit=lambda _: None)

    def scheduler(self, roots=None, **kwargs):
        return incremental_scheduler.Scheduler(self.start, self.end, *(roots or self.roots), **kwargs)

    def test_root_alias_rejected_before_lock_or_report_read(self):
        for position in range(4):
            with self.subTest(position=position):
                alias = self.root/f"alias-{position}"
                alias.symlink_to(self.roots[position], target_is_directory=True)
                roots = self.roots.copy()
                roots[position] = alias
                with patch.object(Path, "read_text", side_effect=AssertionError("read")), patch.object(
                        process_history, "lock", side_effect=AssertionError("locked")):
                    with self.assertRaisesRegex(ValueError, "alias"):
                        self.process(roots)
                    with self.assertRaisesRegex(ValueError, "alias"):
                        self.scheduler(roots)

    def test_date_label_and_traversal_rejected_before_filesystem_admission(self):
        for root in (self.root/"2025/01", self.root/"2025-01"/"reports",
                     self.root/"raw/../reports"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                guard_root(root)

    def test_process_rejects_report_alias_before_conversion(self):
        raw, _, _, out = self.roots
        (raw/"2016/12").mkdir(parents=True)
        (raw/"2016/12/manifest.json").write_text("{}")
        (out/"2016-12.json").symlink_to(self.root/"missing")
        with patch.object(process_history, "convert", side_effect=AssertionError("converted")), patch.object(
                Path, "read_text", side_effect=AssertionError("read")), self.assertRaisesRegex(ValueError, "alias"):
            self.process()

    def test_scheduler_rejects_index_alias_before_read(self):
        (self.roots[3]/"scheduler-index.json").symlink_to(self.root/"missing")
        with patch.object(Path, "read_text", side_effect=AssertionError("read")), self.assertRaisesRegex(ValueError, "alias"):
            self.scheduler()

    def test_scheduler_rejects_registry_and_sidecar_alias_before_use(self):
        for name in (NAME, NAME+"-wal", NAME+"-shm", NAME+"-journal"):
            with self.subTest(name=name):
                path = self.roots[3]/name
                path.symlink_to(self.root/"missing")
                try:
                    with patch.object(Path, "read_text", side_effect=AssertionError("read")), self.assertRaisesRegex(ValueError, "alias"):
                        self.scheduler(experiment=True)
                finally:
                    path.unlink()

    def test_scheduler_rejects_report_hardlink_before_hashing(self):
        s = self.scheduler()
        copy = self.root/"synthetic"
        copy.write_text("{}")
        os.link(copy, self.roots[3]/"2016-12.json")
        with patch.object(incremental_scheduler, "sha", side_effect=AssertionError("hashed")), self.assertRaisesRegex(ValueError, "single-link"):
            s.cycle(lambda _: None)

    def test_scheduler_rejects_raw_partition_alias_even_if_manifest_missing(self):
        s = self.scheduler()
        raw = self.roots[0]
        (raw/"2016").mkdir()
        (raw/"2016/12").symlink_to(self.root/"missing", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "alias"):
            s.cycle(lambda _: None)

    def test_scheduler_signature_and_report_deny_reserved_month_before_stat(self):
        s = self.scheduler()
        with patch.object(Path, "lstat", side_effect=AssertionError("stat")):
            for operation in (s.signature, s.report):
                with self.subTest(operation=operation), self.assertRaisesRegex(ValueError, "development period"):
                    operation(date(2025, 1, 1))

    def test_scheduler_rejects_noncanonical_or_restricted_receipt_keys(self):
        s = self.scheduler()
        index = self.roots[3]/"scheduler-index.json"
        for key in ("2025-01", "2016/12", "2016-2"):
            with self.subTest(key=key):
                index.write_text(json.dumps({"config": s.config, "reports": {key: "0"*64}}))
                with self.assertRaises(ValueError):
                    self.scheduler()

    def test_guard_rechecks_report_after_worker_before_hash(self):
        raw, _, _, out = self.roots
        (raw/"2016/12").mkdir(parents=True)
        (raw/"2016/12/manifest.json").write_text("{}")
        def worker(*args, **kwargs):
            (out/"2016-12.json").symlink_to(self.root/"missing")
            return 1
        s = self.scheduler(worker=worker)
        with patch.object(incremental_scheduler, "sha", side_effect=AssertionError("hashed")), self.assertRaisesRegex(ValueError, "alias"):
            s.cycle(lambda _: None)

    def test_history_service_rejects_output_alias_before_lock_or_watchdog(self):
        alias = self.root/"redirected"
        alias.symlink_to(self.roots[3], target_is_directory=True)
        with patch("sys.argv", ["history_service", "--output", str(alias), "--confirm-utc"]), patch.object(
                history_service, "lock", side_effect=AssertionError("locked")), patch.object(
                history_service, "Watchdog", side_effect=AssertionError("watchdog")), self.assertRaisesRegex(ValueError, "alias"):
            history_service.main()
