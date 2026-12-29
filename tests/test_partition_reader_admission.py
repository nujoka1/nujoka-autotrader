"""Synthetic boundary fixtures; no historical datasets or broker connectivity."""
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from autotrader import calendar_audit, candle_store, warehouse
from autotrader.development_boundary import guard_paths


class PartitionReaderAdmissionTests(unittest.TestCase):
    first = date(2024, 12, 1)
    last = date(2024, 12, 31)

    def readers(self, source, dest, first=None, last=None):
        first = first or self.first
        last = last or self.last
        return (
            lambda: warehouse.convert(source, dest, first, last, True),
            lambda: candle_store.build(source, dest, first, last),
            lambda: calendar_audit.audit_month(source, dest, first, last),
        )

    def assert_denied(self, readers, message):
        for reader in readers:
            with self.subTest(reader=reader), patch.object(
                    Path, "read_text", side_effect=AssertionError("manifest accessed")), patch.object(
                    Path, "open", side_effect=AssertionError("payload accessed")), self.assertRaisesRegex(
                    ValueError, message):
                reader()

    def test_conflicting_named_partitions_denied_before_contents(self):
        self.assert_denied(self.readers(Path("synthetic/2024/11"), Path("out/2024/12")), "does not match")
        self.assert_denied(self.readers(Path("synthetic/2024/12"), Path("out/2025/01")), "development")
        self.assert_denied(self.readers(Path("synthetic/2025/01/nested"), Path("out/2024/12")), "nested")

    def test_unnamed_or_mixed_partitions_denied_before_any_metadata_or_payload(self):
        named = Path("fixture/2024/12")
        unnamed = Path("fixture/unnamed")
        for source, dest in ((unnamed, unnamed), (named, unnamed), (unnamed, named)):
            with self.subTest(source=source, dest=dest), patch.object(
                    Path, "lstat", side_effect=AssertionError("metadata accessed")), patch.object(
                    Path, "mkdir", side_effect=AssertionError("directory created")):
                self.assert_denied(self.readers(source, dest), "explicit development YYYY/MM")

    def test_noncanonical_and_traversal_paths_denied_before_contents(self):
        named = Path("fixture/2024/12")
        for invalid, message in ((Path("fixture/2024/2"), "invalid development month"),
                                 (Path("fixture/2024/12/extra"), "nested"),
                                 (Path("fixture/../2024/12"), "invalid partition path")):
            with self.subTest(invalid=invalid):
                self.assert_denied(self.readers(invalid, named), message)
                self.assert_denied(self.readers(named, invalid), message)

    def test_partial_month_denied_before_contents(self):
        self.assert_denied(self.readers(Path("synthetic"), Path("out"), last=date(2024,12,30)), "month end")
        self.assert_denied(self.readers(Path("synthetic"), Path("out"), first=date(2024,12,2)), "invalid month")

    def test_ancestor_symlink_denied_before_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root/"target"
            target.mkdir()
            link = root/"redirected"
            link.symlink_to(target, target_is_directory=True)
            self.assert_denied(self.readers(link/"2024/12", root/"out/2024/12"), "alias")
            self.assert_denied(self.readers(root/"input/2024/12", link/"2024/12"), "alias")

    def test_artifact_symlink_denied_even_when_target_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/"source/2024/12"
            source.mkdir(parents=True)
            (source/"manifest.json").symlink_to(source/"missing")
            self.assert_denied(self.readers(source, Path(tmp)/"out/2024/12"), "alias")

    def test_hardlinked_manifest_denied_before_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root/"source/2024/12"
            source.mkdir(parents=True)
            original = root/"synthetic"
            original.write_text("{}")
            os.link(original, source/"manifest.json")
            self.assert_denied(self.readers(source, root/"out/2024/12"), "single-link")

    def test_nonregular_manifest_denied_before_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/"source/2024/12"
            source.mkdir(parents=True)
            (source/"manifest.json").mkdir()
            self.assert_denied(self.readers(source, Path(tmp)/"out/2024/12"), "regular")

    def test_each_payload_and_existing_output_is_checked(self):
        cases = (
            (warehouse.convert, "ticks.csv", "ticks.parquet", True),
            (candle_store.build, "ticks.parquet", "15_mid.csv", False),
            (calendar_audit.audit_month, "ticks.csv", "ticks.parquet", False),
        )
        for fn, source_name, dest_name, utc in cases:
            for output in (False, True):
                with self.subTest(fn=fn.__name__, output=output), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    source, dest = root/"source/2024/12", root/"dest/2024/12"
                    source.mkdir(parents=True)
                    dest.mkdir(parents=True)
                    artifact = dest/dest_name if output else source/source_name
                    artifact.symlink_to(root/"missing")
                    kwargs = {"utc_confirmed": True} if utc else {}
                    self.assert_denied((lambda: fn(source, dest, self.first, self.last, **kwargs),), "alias")

    def test_admission_accepts_regular_artifacts_and_missing_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"2024/12"
            root.mkdir(parents=True)
            (root/"manifest.json").write_text("{}")
            guard_paths(root, self.first, ("manifest.json", "ticks.csv"))
            guard_paths(root.parent.parent/"output"/"2024/12", self.first, ("manifest.json",))

    def test_reuse_rejects_wrong_manifest_month_before_hashing(self):
        # Stub only the optional dependency: all actual payload reads are forbidden.
        pa = ModuleType("pyarrow")
        pq = ModuleType("pyarrow.parquet")
        pa.parquet = pq
        with tempfile.TemporaryDirectory() as tmp:
            source, dest = Path(tmp)/"source/2024/12", Path(tmp)/"dest/2024/12"
            source.mkdir(parents=True)
            dest.mkdir(parents=True)
            manifests = [
                json.dumps({"start": str(self.first), "end_inclusive": str(self.last), "validation": {}}),
                json.dumps({"start": "2024-11-01", "end_inclusive": "2024-11-30"}),
            ]
            with patch.dict("sys.modules", {"pyarrow": pa, "pyarrow.parquet": pq}), patch.object(
                    Path, "read_text", side_effect=manifests) as reads, patch.object(
                    warehouse, "sha", side_effect=AssertionError("hashed before admission")):
                with self.assertRaisesRegex(ValueError, "manifest does not match"):
                    warehouse.convert(source, dest, self.first, self.last, True)
                self.assertEqual(reads.call_count, 2)
