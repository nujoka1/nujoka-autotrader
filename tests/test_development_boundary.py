"""Synthetic date-boundary tests; no reserved market data is accessed."""
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from autotrader import warehouse, candle_store, process_history, history_service
from autotrader.incremental_scheduler import Scheduler


class DevelopmentBoundaryTests(unittest.TestCase):
    def test_partition_readers_reject_reserved_dates_before_io(self):
        start, stop = date(2025, 1, 1), date(2025, 1, 31)
        missing = Path("must-not-be-read")
        with patch.object(Path, "read_text", side_effect=AssertionError("unexpected read")):
            with self.assertRaisesRegex(ValueError, "development period"):
                warehouse.convert(missing, missing, start, stop, True)
            with self.assertRaisesRegex(ValueError, "development period"):
                candle_store.build(missing, missing, start, stop)

    def test_processing_rejects_cross_boundary_even_without_experiment(self):
        roots = tuple(Path(x) for x in ("raw", "warehouse", "candles", "output"))
        with patch.object(Path, "resolve", side_effect=AssertionError("unexpected path access")):
            with self.assertRaisesRegex(ValueError, "development period"):
                process_history.process(date(2024, 12, 1), date(2025, 2, 1),
                                        *roots, utc_confirmed=True)
            with self.assertRaisesRegex(ValueError, "development period"):
                Scheduler(date(2024, 12, 1), date(2025, 2, 1), *roots)

    def test_cli_rejects_reserved_range_before_creating_directories(self):
        for module in (warehouse, candle_store, history_service):
            with self.subTest(module=module.__name__):
                args = ["program", "--start", "2024-12-01", "--end", "2025-02-01"]
                if module is warehouse:
                    args += ["--confirm-utc"]
                if module is history_service:
                    args += ["--confirm-utc", "--output", "unused"]
                with patch("sys.argv", args), patch.object(
                    Path, "mkdir", side_effect=AssertionError("unexpected write")
                ):
                    with self.assertRaises(SystemExit) as caught:
                        module.main()
                    self.assertEqual(caught.exception.code, 2)
