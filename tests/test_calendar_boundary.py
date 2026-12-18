import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from autotrader import calendar_audit

class CalendarBoundaryTests(unittest.TestCase):
    def test_reserved_partition_rejected_before_read(self):
        with patch.object(Path, "read_text", side_effect=AssertionError("unexpected read")):
            with self.assertRaisesRegex(ValueError, "development period"):
                calendar_audit.audit_month(Path("unused"), Path("unused"),
                                           date(2025,1,1), date(2025,1,31))

    def test_cross_boundary_cli_rejected_before_read(self):
        with patch("sys.argv", ["audit", "--start", "2024-12-01",
                                "--end", "2025-02-01", "--output", "unused"]), patch.object(
                                    Path, "is_file", side_effect=AssertionError("unexpected access")):
            with self.assertRaises(SystemExit) as caught:
                calendar_audit.main()
            self.assertEqual(caught.exception.code, 2)
