import json
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader import qdm_bulk, qdm_context

START = date(2016, 12, 1)
END = date(2017, 1, 1)
STOP = date(2016, 12, 31)
REGISTRY = (
    ",".join(qdm_context.EXPECTED_HEADER) + "\n"
    'GBPUSD,GBPUSD,TICK,"(UTC) Coordinated Universal Time, DST: No",,,,,Dukascopy,Forex\n'
)
CSV = "DateTime,Bid,Ask,Volume\n20161201 00:00:00.156,1.05903,1.05906,1\n"


class ContextPlanTests(unittest.TestCase):
    def test_month_plan_and_cutoff(self):
        jobs = qdm_context.plan(["GBPUSD", "USDJPY"], START, END)
        self.assertEqual(jobs, (("GBPUSD", START, STOP), ("USDJPY", START, STOP)))
        self.assertEqual(len(qdm_context.plan(["GBPUSD"], START, date(2025, 1, 1))), 97)

    def test_invalid_scope_before_any_io(self):
        with patch.object(qdm_context, "_directory") as directory:
            for symbols, first, end in [
                (["EURUSD"], START, END),
                (["GBPUSD", "GBPUSD"], START, END),
                (["../GBPUSD"], START, END),
                (["GBPUSD"], START, date(2025, 2, 1)),
                (["GBPUSD"], date(2016, 11, 1), END),
                (["GBPUSD"], date(2016, 12, 2), END),
            ]:
                with self.subTest(symbols=symbols, first=first, end=end):
                    with self.assertRaises(ValueError):
                        qdm_context.run(Path("missing"), Path("missing"), symbols, first, end)
            directory.assert_not_called()

    def test_registry_metadata_only_requested(self):
        registry = qdm_context.verify_registry(REGISTRY, ["GBPUSD"])
        self.assertEqual(registry["GBPUSD"]["source"], "Dukascopy")
        self.assertEqual(registry["GBPUSD"]["timezone_configured"], "UTC")
        self.assertNotIn("Total records", registry["GBPUSD"])

    def test_registry_rejects_wrong_source_timeframe_timezone_and_missing(self):
        for value in [REGISTRY.replace("Dukascopy", "Yahoo"), REGISTRY.replace("TICK", "M1"),
                      REGISTRY.replace("DST: No", "DST: Yes"), REGISTRY + REGISTRY]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    qdm_context.verify_registry(value, ["GBPUSD"])
        with self.assertRaises(ValueError):
            qdm_context.verify_registry(REGISTRY, ["USDJPY"])

    def test_partition_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "2016/12"
            folder.mkdir(parents=True)
            (folder / "ticks.csv").symlink_to(root / "outside")
            with self.assertRaises(ValueError):
                qdm_context._partition_paths(root, START)

    def test_run_routes_only_to_context_and_passes_shared_lock(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            original = base / "data/raw/dukascopy/EURUSD"
            original.mkdir(parents=True)
            qdm = base / "qdmcli"
            qdm.touch()
            with patch.object(qdm_context.subprocess, "run",
                              return_value=subprocess.CompletedProcess([], 0, REGISTRY)) as proc:
                with patch.object(qdm_bulk, "acquire", return_value="structural_only") as acquire:
                    qdm_context.run(qdm, base, ["GBPUSD"], START, END)
                    self.assertEqual(proc.call_args.args[0], [str(qdm), "-symbol", "action=list"])
                    self.assertTrue(proc.call_args.kwargs["pass_fds"])
                    acquire.assert_called_once_with(
                        qdm, base / "data/context/raw/dukascopy/GBPUSD",
                        START, STOP, 100, symbol="GBPUSD")
            self.assertTrue((original / ".qdm-bulk.lock.flock").exists())


class ContextPublicationTests(unittest.TestCase):
    def _fake_invoke(self, qdm, args, log):
        if "action=export" in args:
            path = next(a.split("=", 1)[1] for a in args if a.startswith("outputdir="))
            symbol = next(a.split("=", 1)[1] for a in args if a.startswith("symbols="))
            (Path(path) / (symbol + "-TICK-No Session.csv")).write_text(CSV)

    def test_explicit_symbol_publish_reuse_and_identity_check(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with patch.object(qdm_bulk, "invoke", side_effect=self._fake_invoke) as invoke:
                self.assertEqual(qdm_bulk.acquire(Path("qdm"), root, START, STOP, 0, symbol="GBPUSD"), "structural_only")
                self.assertTrue(all("symbols=GBPUSD" in c.args[1] for c in invoke.call_args_list))
                manifest = root / "2016/12/manifest.json"
                record = json.loads(manifest.read_text())
                self.assertEqual((record["symbol"], record["source"], record["timeframe"]),
                                 ("GBPUSD", "dukascopy", "TICK"))
                self.assertFalse(record["validation"]["calendar_reconciled"])
                self.assertEqual(qdm_bulk.acquire(Path("qdm"), root, START, STOP, 0, symbol="GBPUSD"), "reused")
                self.assertEqual(invoke.call_count, 2)
                with self.assertRaises(ValueError):
                    qdm_bulk.acquire(Path("qdm"), root, START, STOP, 0, symbol="USDJPY")

    def test_supplemental_direct_boundary_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "new"
            with self.assertRaises(ValueError):
                qdm_bulk.acquire(Path("qdm"), root, date(2025, 1, 1), date(2025, 1, 31), 0, symbol="GBPUSD")
            self.assertFalse(root.exists())

    def test_wrong_export_name_cannot_publish(self):
        def wrong(qdm, args, log):
            if "action=export" in args:
                path = next(a.split("=", 1)[1] for a in args if a.startswith("outputdir="))
                (Path(path) / "EURUSD-TICK-No Session.csv").write_text(CSV)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with patch.object(qdm_bulk, "invoke", side_effect=wrong):
                with self.assertRaises(ValueError):
                    qdm_bulk.acquire(Path("qdm"), root, START, STOP, 0, symbol="GBPUSD")
            self.assertFalse((root / "2016/12/manifest.json").exists())

    def test_legacy_manifest_format_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with patch.object(qdm_bulk, "invoke", side_effect=self._fake_invoke):
                qdm_bulk.acquire(Path("qdm"), root, START, STOP, 0)
            record = json.loads((root / "2016/12/manifest.json").read_text())
            self.assertEqual(set(record), {"start", "end_inclusive", "validation"})


if __name__ == "__main__":
    unittest.main()
