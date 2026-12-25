import unittest
from datetime import datetime,timedelta,timezone
from decimal import Decimal as D
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from urllib.error import HTTPError
from autotrader.paper import Quote,Limits,benchmark
from autotrader.history import download,import_csv

class RegressionTests(unittest.TestCase):
    def test_entry_cutoff_independent_of_exit_date(self):
        start=datetime(2024,1,15,22,56,tzinfo=timezone.utc)
        q=[Quote(start+timedelta(minutes=i),D(v),D(v)+D(".0001")) for i,v in enumerate(["1","1","1.001","1.002","1.003"])]
        limits=replace(Limits(),minimum=D(1),step=D(1))
        later=q[:-1]+[replace(q[-1],time=start+timedelta(hours=2))]
        self.assertEqual(benchmark(q,"trend",limits,2),benchmark(later,"trend",limits,2))
    def test_cutoff_rejects(self):
        start=datetime(2024,1,15,23,tzinfo=timezone.utc)
        q=[Quote(start+timedelta(minutes=i),D(v),D(v)+D(".0001")) for i,v in enumerate(["1","1","1.001","1.002","1.003"])]
        self.assertEqual(benchmark(q,"trend",replace(Limits(),minimum=D(1),step=D(1)),2).trades,0)
    def test_retry_limit(self):
        err=HTTPError("https://example.invalid",429,"limited",{"Retry-After":"3"},None)
        opener=Mock(side_effect=err)
        sleeper=Mock()
        with self.assertRaises(HTTPError):
            download("https://example.invalid",opener,sleeper)
        self.assertEqual(opener.call_count,3)
        self.assertEqual(sleeper.call_count,2)
        sleeper.assert_called_with(3)
    def test_long_delay_aborts(self):
        opener=Mock(side_effect=HTTPError("https://example.invalid",429,"limited",{"Retry-After":"120"},None))
        sleeper=Mock()
        with self.assertRaises(HTTPError):
            download("https://example.invalid",opener,sleeper)
        sleeper.assert_not_called()
    def test_csv_valid(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"2024/01/quotes.csv"
            p.parent.mkdir(parents=True)
            p.write_text("timestamp,bid,ask\n2024-01-15T12:00:00+00:00,1.1,1.1001\n")
            q,h=import_csv(p)
            self.assertEqual(len(q),1)
            self.assertEqual(len(h),64)
    def test_csv_missing_minute(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"2024/01/quotes.csv"
            p.parent.mkdir(parents=True)
            p.write_text("timestamp,bid,ask\n2024-01-15T12:00:00+00:00,1.1,1.1001\n2024-01-15T12:02:00+00:00,1.1,1.1001\n")
            with self.assertRaisesRegex(ValueError, "missing minute"):
                import_csv(p)
