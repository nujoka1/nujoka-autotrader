"""Boundary tests use synthetic JSON and SQLite rows only."""
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader import experiment_aggregation as aggregation, experiment_registry as registry
from test_experiment_registry import report


class RegistryReaderAdmissionTests(unittest.TestCase):
    first = date(2016, 12, 1)
    end = date(2017, 2, 1)
    fingerprint = "e"*64

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root/registry.NAME
        self.index = self.root/"scheduler-index.json"
        self.path = self.root/"2016-12.json"

    def register_fixture(self):
        data = json.dumps(report()).encode()
        self.path.write_bytes(data)
        checksum = registry.sha256(data)
        registry.register(self.path, "2016-12", self.fingerprint, checksum)
        return checksum

    def forbid_io(self):
        return patch.object(Path, "read_bytes", side_effect=AssertionError("unexpected payload read"))

    def test_direct_registration_rejects_month_and_filename_before_io(self):
        for month, path in (("2025-01", self.root/"2025-01.json"),
                            ("2016-12", self.root/"2025-01.json")):
            with self.subTest(month=month), self.forbid_io(), patch.object(
                    sqlite3, "connect", side_effect=AssertionError("database opened")), self.assertRaises(ValueError):
                registry.register(path, month, self.fingerprint, "a"*64)

    def test_direct_registration_rejects_report_symlink(self):
        self.path.symlink_to(self.root/"missing")
        with self.forbid_io(), patch.object(sqlite3, "connect", side_effect=AssertionError("database opened")), self.assertRaisesRegex(ValueError, "alias"):
            registry.register(self.path, "2016-12", self.fingerprint, "a"*64)

    def test_direct_registry_rejects_database_hardlink_before_open(self):
        target = self.root/"synthetic"
        target.write_text("fixture")
        os.link(target, self.db)
        with self.forbid_io(), patch.object(sqlite3, "connect", side_effect=AssertionError("database opened")):
            for fn in (lambda: registry.list_records(self.db),
                       lambda: registry.register(self.path, "2016-12", self.fingerprint, "a"*64)):
                with self.subTest(fn=fn), self.assertRaisesRegex(ValueError, "single-link"):
                    fn()

    def test_registry_rejects_sidecar_alias_before_open(self):
        for suffix in ("-wal", "-shm", "-journal"):
            with self.subTest(suffix=suffix):
                sidecar = self.db.with_name(self.db.name+suffix)
                sidecar.symlink_to(self.root/"missing")
                try:
                    with patch.object(sqlite3, "connect", side_effect=AssertionError("database opened")), self.assertRaisesRegex(ValueError, "alias"):
                        registry.list_records(self.db)
                finally:
                    sidecar.unlink()

    def test_registry_rejects_aliased_root_and_noncanonical_database_name(self):
        real = self.root/"real"
        real.mkdir()
        link = self.root/"redirected"
        link.symlink_to(real, target_is_directory=True)
        with patch.object(sqlite3, "connect", side_effect=AssertionError("database opened")):
            with self.assertRaisesRegex(ValueError, "alias"):
                registry.list_records(link/registry.NAME)
            with self.assertRaisesRegex(ValueError, "filename"):
                registry.list_records(self.root/"other.sqlite3")

    def test_mixed_registry_refused_before_record_selection(self):
        checksum = self.register_fixture()
        connect = sqlite3.connect
        for month in ("2025-01", "2016-2"):
            with self.subTest(month=month):
                with connect(self.db) as conn:
                    conn.execute("INSERT INTO runs VALUES (?, ?, ?, ?)", (month, "bad", "other", "not JSON"))
                statements = []
                def traced(*args, **kwargs):
                    conn = connect(*args, **kwargs)
                    conn.set_trace_callback(statements.append)
                    return conn
                with patch.object(sqlite3, "connect", side_effect=traced):
                    for fn in (lambda: registry.list_records(self.db),
                               lambda: registry.register(self.path, "2016-12", self.fingerprint, checksum, audit=True),
                               lambda: registry.register(self.path, "2016-12", self.fingerprint, checksum)):
                        with self.subTest(fn=fn), self.assertRaisesRegex(ValueError, "nondevelopment month"):
                            fn()
                selects = [s.lower() for s in statements if s.lstrip().lower().startswith("select")]
                self.assertTrue(any("select 1 from runs" in s for s in selects))
                self.assertFalse(any("record" in s.split(" from ")[0] for s in selects))
                with connect(self.db) as conn:
                    conn.execute("DELETE FROM runs WHERE month=?", (month,))
        self.assertEqual(len(registry.list_records(self.db)), 5)

    def test_list_rejects_record_metadata_mismatch(self):
        self.register_fixture()
        rows = registry.list_records(self.db)
        first = rows[0]
        first["dataset"]["start"] = "2025-01-01"
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE runs SET record=? WHERE run_id=?", (json.dumps(first), first["run_id"]))
        with self.assertRaisesRegex(ValueError, "provenance mismatch"):
            registry.list_records(self.db)

    def test_aggregation_range_rejected_without_io(self):
        with self.forbid_io(), self.assertRaisesRegex(ValueError, "development period"):
            aggregation.aggregate(self.root, self.first, date(2025, 2, 1))

    def test_aggregation_rejects_index_and_registry_alias_before_content(self):
        for artifact in (self.index, self.db):
            with self.subTest(artifact=artifact):
                artifact.symlink_to(self.root/"missing")
                try:
                    with self.forbid_io(), self.assertRaisesRegex(ValueError, "alias"):
                        aggregation.aggregate(self.root, self.first, self.end)
                finally:
                    artifact.unlink()

    def test_aggregation_mixed_index_refused_before_report_read(self):
        value = {"config": {"fingerprint": self.fingerprint},
                 "reports": {"2016-12": "a"*64, "2017-01": "b"*64, "2025-01": "c"*64}}
        self.index.write_text(json.dumps(value))
        original = Path.read_bytes
        def index_only(path):
            if path != self.index:
                raise AssertionError("report payload read before admission")
            return original(path)
        with patch.object(Path, "read_bytes", index_only), self.assertRaisesRegex(ValueError, "development period"):
            aggregation.aggregate(self.root, self.first, self.end)

    def test_aggregation_preflights_all_requested_paths_before_report_read(self):
        value = {"config": {"fingerprint": self.fingerprint},
                 "reports": {"2016-12": "a"*64, "2017-01": "b"*64}}
        self.index.write_text(json.dumps(value))
        self.path.write_text("unreadable synthetic")
        (self.root/"2017-01.json").symlink_to(self.root/"missing")
        original = Path.read_bytes
        def index_only(path):
            if path != self.index:
                raise AssertionError("report payload read before admission")
            return original(path)
        with patch.object(Path, "read_bytes", index_only), self.assertRaisesRegex(ValueError, "alias"):
            aggregation.aggregate(self.root, self.first, self.end)
