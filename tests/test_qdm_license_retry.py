"""Offline regressions for QDM startup license-server connectivity failures."""
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from autotrader import qdm_bulk, qdm_context


START = date(2016, 12, 1)
STOP = date(2016, 12, 31)
END = date(2017, 1, 1)
LICENSE_ERROR = (
    "Cannot reach license server after retries.\n"
    "Exit app - Cannot verify license - the license server is unreachable. "
    "Please check your internet connection and try again.\n"
)
CSV = "DateTime,Bid,Ask,Volume\n20161201 00:00:00.156,1.2,1.20003,1\n"
REGISTRY = (",".join(qdm_context.EXPECTED_HEADER) + "\n"
            'GBPUSD,GBPUSD,TICK,"(UTC) Coordinated Universal Time, DST: No",,,,,Dukascopy,Forex\n')


class QdmLicenseRetryTests(unittest.TestCase):
    def test_failure_classification_uses_only_current_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "qdm.log"
            log.write_text(LICENSE_ERROR)

            def fail_with(output):
                def popen(*args, **kwargs):
                    kwargs["stdout"].write(output.encode())
                    child = MagicMock()
                    child.__enter__.return_value.wait.return_value = 1
                    return child
                with patch.object(qdm_bulk.subprocess, "Popen", side_effect=popen):
                    with self.assertRaises(qdm_bulk.QdmFailure) as caught:
                        qdm_bulk.invoke(Path("qdm"), ["-data", "action=export"], log)
                return caught.exception.license_unreachable

            self.assertFalse(fail_with("Unknown export error\n"))
            self.assertFalse(fail_with(""))
            self.assertTrue(fail_with(LICENSE_ERROR))
            self.assertFalse(fail_with(LICENSE_ERROR + "Unexpected error\n"))
            self.assertFalse(qdm_bulk.license_server_unreachable(2, LICENSE_ERROR))
            self.assertFalse(qdm_bulk.license_server_unreachable(1, "Invalid license\n"))

    def test_retry_export_does_not_repeat_successful_update_and_reuses(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            phases = []

            def invoke(qdm, args, log):
                phases.append(args[1])
                if phases == ["action=update", "action=export"]:
                    raise qdm_bulk.QdmFailure("offline", license_unreachable=True)
                if args[1] == "action=export":
                    output = next(x.split("=", 1)[1] for x in args if x.startswith("outputdir="))
                    (Path(output) / "GBPUSD-TICK-No Session.csv").write_text(CSV)

            with patch.object(qdm_bulk, "invoke", side_effect=invoke), \
                    patch.object(qdm_bulk, "sleep") as sleep:
                self.assertEqual(qdm_bulk.acquire(Path("qdm"), root, START, STOP, 0,
                                                  symbol="GBPUSD"), "structural_only")
                sleep.assert_called_once_with(60)
                self.assertEqual(phases, ["action=update", "action=export", "action=export"])
                self.assertEqual(qdm_bulk.acquire(Path("qdm"), root, START, STOP, 0,
                                                  symbol="GBPUSD"), "reused")
                self.assertEqual(len(phases), 3)

    def test_unknown_or_partial_export_stops_without_retry(self):
        for partial, recognized in [(False, False), (True, True)]:
            with self.subTest(partial=partial), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)

                def invoke(qdm, args, log):
                    if args[1] == "action=export":
                        if partial:
                            (root / "2016/12/staging/partial.csv").write_text("partial")
                        raise qdm_bulk.QdmFailure("failed", license_unreachable=recognized)

                with patch.object(qdm_bulk, "invoke", side_effect=invoke) as proc, \
                        patch.object(qdm_bulk, "sleep") as sleep:
                    with self.assertRaises(qdm_bulk.QdmFailure):
                        qdm_bulk.acquire(Path("qdm"), root, START, STOP, 0, symbol="GBPUSD")
                    self.assertEqual(proc.call_count, 2)
                    sleep.assert_not_called()
                self.assertFalse((root / "2016/12/manifest.json").exists())
                if partial:
                    self.assertEqual((root / "2016/12/staging/partial.csv").read_text(), "partial")

    def test_retries_exhaust_at_bounded_limit(self):
        operation = MagicMock(side_effect=qdm_bulk.QdmFailure("offline", license_unreachable=True))
        with patch.object(qdm_bulk, "sleep") as sleep:
            with self.assertRaises(qdm_bulk.QdmFailure):
                qdm_bulk.retry_license_failure(operation, "export")
        self.assertEqual(operation.call_count, 6)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [60, 120, 300, 600, 900])

    def test_retry_rechecks_safety_after_delay(self):
        operation = MagicMock(side_effect=qdm_bulk.QdmFailure("offline", license_unreachable=True))
        guard = MagicMock(side_effect=[True, False])
        with patch.object(qdm_bulk, "sleep"):
            with self.assertRaises(qdm_bulk.QdmFailure):
                qdm_bulk.retry_license_failure(operation, "export", safe_to_retry=guard)
        operation.assert_called_once()

    def test_registry_retries_only_license_connectivity_error(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "data/raw/dukascopy/EURUSD").mkdir(parents=True)
            qdm = base / "qdmcli"
            qdm.touch()
            offline = subprocess.CalledProcessError(1, ["qdm"], output=LICENSE_ERROR)
            healthy = subprocess.CompletedProcess([], 0, REGISTRY)
            with patch.object(qdm_context.subprocess, "run", side_effect=[offline, healthy]) as proc, \
                    patch.object(qdm_bulk, "acquire", return_value="structural_only") as acquire, \
                    patch.object(qdm_bulk, "sleep") as sleep:
                qdm_context.run(qdm, base, ["GBPUSD"], START, END)
                self.assertEqual(proc.call_count, 2)
                sleep.assert_called_once_with(60)
                acquire.assert_called_once()
            unknown = subprocess.CalledProcessError(1, ["qdm"], output="Invalid license\n")
            with patch.object(qdm_context.subprocess, "run", side_effect=unknown) as proc, \
                    patch.object(qdm_bulk, "acquire") as acquire, \
                    patch.object(qdm_bulk, "sleep") as sleep:
                with self.assertRaises(subprocess.CalledProcessError):
                    qdm_context.run(qdm, base, ["GBPUSD"], START, END)
                proc.assert_called_once()
                sleep.assert_not_called()
                acquire.assert_not_called()

    def test_legacy_primary_acquisition_remains_fail_fast(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(qdm_bulk, "invoke", side_effect=qdm_bulk.QdmFailure("offline", license_unreachable=True)) as proc, \
                patch.object(qdm_bulk, "sleep") as sleep:
            with self.assertRaises(qdm_bulk.QdmFailure):
                qdm_bulk.acquire(Path("qdm"), Path(directory), START, STOP, 0)
            proc.assert_called_once()
            sleep.assert_not_called()
