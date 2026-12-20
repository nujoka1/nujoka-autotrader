"""Regression for the observed QDM 126.3239 empty GBPUSD symbol."""
import json
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader import qdm_bulk, qdm_context

HEADER = ",".join(qdm_context.EXPECTED_HEADER) + "\n"
EMPTY = "GBPUSD,GBPUSD,TICK,,,,0,0,Dukascopy,Forex\n"
POPULATED = ('GBPUSD,GBPUSD,TICK,"(UTC) Coordinated Universal Time, DST: No",'
             '2016.12.01,2016.12.31,31,1,Dukascopy,Forex\n')
BAD_POPULATED = "GBPUSD,GBPUSD,TICK,,2016.12.01,2016.12.31,31,1,Dukascopy,Forex\n"
START, END = date(2016, 12, 1), date(2017, 1, 1)
CSV = "DateTime,Bid,Ask,Volume\n20161201 00:00:00.156,1.2,1.20003,1\n"


class EmptyQdmRegistryTests(unittest.TestCase):
    def test_exact_observed_empty_row_allowed_only_at_preflight(self):
        result = qdm_context.verify_registry(HEADER + EMPTY, ["GBPUSD"], allow_empty=True)
        self.assertIsNone(result["GBPUSD"]["timezone_configured"])
        with self.assertRaises(ValueError):
            qdm_context.verify_registry(HEADER + EMPTY, ["GBPUSD"])

    def test_unknown_timezone_with_nonzero_counts_is_never_accepted(self):
        for bad in [BAD_POPULATED, EMPTY.replace(",0,0,", ",1,0,"),
                    EMPTY.replace(",0,0,", ",0,1,"),
                    EMPTY.replace("TICK", "M1"), EMPTY.replace("Dukascopy", "Yahoo")]:
            with self.subTest(row=bad):
                with self.assertRaises(ValueError):
                    qdm_context.verify_registry(HEADER + bad, ["GBPUSD"], allow_empty=True)

    def _run(self, after_update, expect_success):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "data/raw/dukascopy/EURUSD").mkdir(parents=True)
            qdm = base / "qdmcli"
            qdm.touch()
            events = []

            def registry(*args, **kwargs):
                events.append("registry")
                row = EMPTY if events == ["registry"] else after_update
                return subprocess.CompletedProcess([], 0, HEADER + row)

            def invoke(qdm, args, log):
                if "action=update" in args:
                    events.append("update")
                else:
                    events.append("export")
                    out = next(x.split("=", 1)[1] for x in args if x.startswith("outputdir="))
                    (Path(out) / "GBPUSD-TICK-No Session.csv").write_text(CSV)

            class Disk:
                free = 200 * 1024**3

            with patch.object(qdm_context.subprocess, "run", side_effect=registry), \
                    patch.object(qdm_bulk, "invoke", side_effect=invoke), \
                    patch.object(qdm_bulk.shutil, "disk_usage", return_value=Disk()):
                if expect_success:
                    qdm_context.run(qdm, base, ["GBPUSD"], START, END)
                else:
                    with self.assertRaises(ValueError):
                        qdm_context.run(qdm, base, ["GBPUSD"], START, END)
            folder = base / "data/context/raw/dukascopy/GBPUSD/2016/12"
            if expect_success:
                self.assertEqual(events, ["registry", "update", "registry", "export"])
                self.assertEqual(json.loads((folder / "manifest.json").read_text())["symbol"], "GBPUSD")
                self.assertTrue((folder / "ticks.csv").is_file())
            else:
                self.assertEqual(events, ["registry", "update", "registry"])
                self.assertFalse((folder / "manifest.json").exists())
                self.assertFalse((folder / "ticks.csv").exists())
                self.assertTrue((folder / "staging").is_dir())

    def test_first_update_followed_by_utc_check_then_export(self):
        self._run(POPULATED, True)

    def test_still_empty_after_update_prevents_export(self):
        self._run(EMPTY, False)

    def test_nonempty_unqualified_after_update_prevents_export(self):
        self._run(BAD_POPULATED, False)


if __name__ == "__main__":
    unittest.main()
