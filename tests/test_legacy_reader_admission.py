"""Synthetic legacy reader boundary regression tests; no network or broker."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from autotrader import history, history_cli, screen_cli


EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
def ms(stamp):
    return int((stamp-EPOCH).total_seconds()*1000)


class LegacyReaderAdmissionTests(unittest.TestCase):
    first = date(2024, 12, 1)
    day = datetime(2024, 12, 1, tzinfo=timezone.utc)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.partition = self.root/"2024/12"
        self.partition.mkdir(parents=True)
        self.csv = self.partition/"quotes.csv"
        self.candles = self.partition/"candles.json"
        self.out = self.root/"result.json"

    def csv_rows(self, times):
        self.csv.write_text("timestamp,bid,ask\n"+"".join(
            t.isoformat()+",1.1,1.1001\n" for t in times))

    def test_hourly_acquisition_denies_entire_cross_boundary_request_before_fetch(self):
        with patch.object(history, "fetch_hour", side_effect=AssertionError("network requested")):
            for start, hours in ((datetime(2024,12,31,23,tzinfo=timezone.utc), 2),
                                 (datetime(2025,1,1,tzinfo=timezone.utc), 1),
                                 (datetime(2024,12,1), 1)):
                with self.subTest(start=start), self.assertRaises(ValueError):
                    history.acquire(start, hours)

    def test_named_csv_wrong_month_rejected_before_payload_read(self):
        with patch("builtins.open", side_effect=AssertionError("CSV opened")):
            with self.assertRaises(ValueError):
                history.import_csv(self.csv, first=date(2024,11,1))
            with self.assertRaises(ValueError):
                history.import_csv(self.root/"2025/01/quotes.csv")

    def test_csv_alias_and_hardlink_rejected_before_payload_read(self):
        target = self.root/"synthetic"
        target.write_text("fixture")
        self.csv.symlink_to(target)
        with patch("builtins.open", side_effect=AssertionError("CSV opened")), self.assertRaisesRegex(ValueError, "alias"):
            history.import_csv(self.csv, first=self.first)
        self.csv.unlink()
        os.link(target, self.csv)
        with patch("builtins.open", side_effect=AssertionError("CSV opened")), self.assertRaisesRegex(ValueError, "single-link"):
            history.import_csv(self.csv, first=self.first)

    def test_named_csv_admits_utc_normalized_rows(self):
        offset = timezone(timedelta(hours=1))
        self.csv_rows([self.day.astimezone(offset), self.day+timedelta(minutes=1)])
        rows, checksum = history.import_csv(self.csv, first=self.first)
        self.assertEqual(rows[0].time, self.day)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(checksum), 64)

    def test_csv_checks_every_timestamp_and_legacy_rows(self):
        self.csv_rows([datetime(2024,12,31,23,59,tzinfo=timezone.utc),
                       datetime(2025,1,1,tzinfo=timezone.utc)])
        with self.assertRaisesRegex(ValueError, "outside admitted"):
            history.import_csv(self.csv, first=self.first)
        unnamed = self.root/"legacy.csv"
        unnamed.write_text("timestamp,bid,ask\n2025-01-01T00:00:00+00:00,1,1.01\n")
        with patch("builtins.open", side_effect=AssertionError("CSV opened")) as opened:
            for kwargs in ({}, {"first": self.first}):
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    history.import_csv(unnamed, **kwargs)
            opened.assert_not_called()

    def test_history_cli_requires_month_and_named_input_before_import(self):
        for args in (["--csv", str(self.csv)],
                     ["--csv", str(self.csv), "--month", "2024-11"],
                     ["--csv", str(self.root/"quotes.csv"), "--month", "2024-12"]):
            with self.subTest(args=args), patch("sys.argv", ["history_cli", *args, "--output", str(self.root/"smoke")]), patch.object(
                    history_cli, "import_csv", side_effect=AssertionError("CSV opened")), self.assertRaises(SystemExit) as caught:
                history_cli.main()
            self.assertEqual(caught.exception.code, 2)

    def test_history_cli_denies_cross_boundary_network_interval(self):
        args = ["history_cli", "--start", "2024-12-31T23:00:00+00:00", "--hours", "2",
                "--output", str(self.root/"smoke")]
        with patch("sys.argv", args), patch.object(history_cli, "acquire", side_effect=AssertionError("network requested")), self.assertRaises(SystemExit):
            history_cli.main()

    def screen(self, path, start, end):
        args = ["screen_cli", str(path), "--start-ms", str(ms(start)), "--end-ms", str(ms(end)),
                "--output", str(self.out)]
        with patch("sys.argv", args):
            screen_cli.main()

    def test_screen_denies_invalid_range_and_mismatched_path_before_open(self):
        for path, start, end in (
                (self.candles, self.day, datetime(2025,1,1,0,15,tzinfo=timezone.utc)),
                (self.candles, self.day+timedelta(minutes=1), self.day+timedelta(hours=1)),
                (self.candles, self.day-timedelta(days=1), self.day+timedelta(hours=1)),
                (self.root/"candles.json", self.day, self.day+timedelta(hours=1)),
                (self.root/"2024/11/candles.json", self.day, self.day+timedelta(hours=1))):
            with self.subTest(path=path,start=start,end=end), patch.object(Path, "open", side_effect=AssertionError("input opened")), self.assertRaises(SystemExit) as caught:
                self.screen(path, start, end)
            self.assertEqual(caught.exception.code, 2)

    def test_screen_denies_symlink_before_open(self):
        self.candles.symlink_to(self.root/"missing")
        with patch.object(Path, "open", side_effect=AssertionError("input opened")), self.assertRaises(SystemExit):
            self.screen(self.candles, self.day, self.day+timedelta(hours=1))

    def test_screen_positive_synthetic_development_export(self):
        rows = [dict(timestamp=ms(self.day)+i*900000, open=100000+i*10,
                     high=100002+i*10, low=99998+i*10, close=100000+i*10, volume=1)
                for i in range(50)]
        self.candles.write_text(json.dumps({"symbolId":1,"period":"M_15","trendbars":rows}))
        self.screen(self.candles, self.day, self.day+timedelta(minutes=50*15))
        value = json.loads(self.out.read_text())
        self.assertEqual(value["rows"], 50)
        self.assertEqual(value["status"], "offline_exploratory")
        self.assertEqual(len(value["results"]), 12)

    def test_screen_rejects_mislabelled_rows_before_report_publication(self):
        rows = [dict(timestamp=ms(datetime(2025,1,1,tzinfo=timezone.utc))+i*900000,
                     open=100000, high=100002, low=99998, close=100000, volume=1)
                for i in range(50)]
        self.candles.write_text(json.dumps({"symbolId":1,"period":"M_15","trendbars":rows}))
        with self.assertRaises(ValueError):
            self.screen(self.candles, self.day, self.day+timedelta(minutes=50*15))
        self.assertFalse(self.out.exists())
