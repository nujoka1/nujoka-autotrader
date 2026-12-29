"""Only synthetic fixture paths and mocked reads: no market data."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader import capital_replay, ml_baseline, research_replay
from autotrader.development_boundary import (
    development_range, development_month, parse_month, guard_paths,
)


class ReplayDevelopmentGuardTests(unittest.TestCase):
    def setUp(self):
        self.w = Path("warehouse")
        self.c = Path("candles")
        self.dev = date(2024, 12, 1)
        self.last = date(2024, 12, 31)

    def forbidden_reads(self):
        return patch.object(Path, "read_text", side_effect=AssertionError("read before admission"))

    def test_direct_replay_cli_rejects_reserved_and_invalid_month_before_runner(self):
        for month in ("2025-01", "2024-13", "2016-11", "2024-1"):
            with self.subTest(month=month), patch("sys.argv", ["replay", "--month", month,
                       "--output", "unused.json"]), patch.object(
                           research_replay, "run", side_effect=AssertionError("unexpected replay")):
                with self.assertRaises(SystemExit) as result:
                    research_replay.main()
                self.assertEqual(result.exception.code, 2)

    def test_direct_multi_replay_rejects_reserved_or_unnamed_without_date(self):
        for w, c in ((self.w/"2025/01", self.c/"2025/01"),
                     (self.w/"2024/12", self.c/"2025/01"),
                     (self.w/"2024/12", self.c/"2024/11"),
                     (self.w/"2025/01/nested", self.c),
                     (self.w, self.c)):
            with self.subTest(w=w,c=c), self.forbidden_reads():
                with self.assertRaises(ValueError):
                    research_replay.run_many(w,c,{})
    
    def test_single_replay_rejects_reserved_named_paths_and_explicit_month(self):
        with self.forbidden_reads():
            with self.assertRaises(ValueError):
                research_replay.run(self.w/"2025/01",self.c/"2025/01")
            with self.assertRaises(ValueError):
                research_replay.run(self.w,self.c,first=date(2025,1,1))

    def test_capital_replay_rejects_reserved_or_inconsistent_interval_before_reads(self):
        with self.forbidden_reads():
            for first,last in ((date(2025,1,1),date(2025,1,31)),
                               (self.dev,date(2025,1,1))):
                with self.subTest(first=first,last=last),self.assertRaises(ValueError):
                    capital_replay.run_month(self.w,self.c,first,last)

    def test_ml_direct_loader_rejects_entire_cross_boundary_range_before_reads(self):
        with self.forbidden_reads(), self.assertRaises(ValueError):
            ml_baseline.load(self.c,self.dev,date(2025,2,1),20)

    def test_valid_end_exclusive_and_month_alignment(self):
        self.assertEqual(development_range(self.dev,date(2025,1,1)),
                         (self.dev,date(2025,1,1)))
        self.assertEqual(development_month(self.dev),(self.dev,self.last))
        self.assertEqual(parse_month("2024-12"),self.dev)
        with self.assertRaises(ValueError):
            development_range(self.dev,date(2024,12,15))

    def test_path_alias_rejected_before_manifest_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            target=root/"other"
            target.mkdir()
            link=root/"warehouse"/"2024"/"12"
            link.parent.mkdir(parents=True)
            link.symlink_to(target,target_is_directory=True)
            with self.forbidden_reads(), self.assertRaisesRegex(ValueError,"alias"):
                research_replay.run_many(link,root/"candles/2024/12",{})
            
    def test_file_alias_rejected_before_manifest_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            partition=root/"warehouse/2024/12"
            partition.mkdir(parents=True)
            (partition/"manifest.json").symlink_to(root/"unrelated")
            with self.forbidden_reads(), self.assertRaisesRegex(ValueError,"alias"):
                guard_paths(partition,self.dev,("manifest.json",))

    def test_mismatched_manifest_rejected_before_loading_price_files(self):
        manifest=json.dumps({"start":"2025-01-01","end_inclusive":"2025-01-31"})
        with patch.object(Path,"read_text",return_value=manifest) as reads, patch.object(
                research_replay,"sha",side_effect=AssertionError("price file read")):
            with self.assertRaisesRegex(ValueError,"manifest does not match"):
                research_replay.run_many(self.w/"2024/12",self.c/"2024/12",{})
            self.assertEqual(reads.call_count,1)

    def test_unnamed_single_replay_rejected_before_any_read(self):
        with self.forbidden_reads(), patch.object(Path, "open", side_effect=AssertionError("unexpected open")):
            with self.assertRaises(ValueError):
                research_replay.run(self.w,self.c)

    def test_explicit_month_cannot_authorize_unnamed_inputs(self):
        for w,c in ((self.w,self.c),(self.w/"2024/12",self.c),
                    (self.w,self.c/"2024/12")):
            for runner in (research_replay.run, research_replay.run_many):
                with self.subTest(w=w,c=c,runner=runner), self.forbidden_reads(), patch.object(
                        Path,"open",side_effect=AssertionError("unexpected open")):
                    with self.assertRaises(ValueError):
                        if runner is research_replay.run_many:
                            runner(w,c,{},first=self.dev)
                        else:
                            runner(w,c,first=self.dev)
