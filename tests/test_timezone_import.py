import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from autotrader.history import import_csv

class TimezoneImportTests(unittest.TestCase):
    def test_utc_normalization(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"2024/01/quotes.csv"
            p.parent.mkdir(parents=True)
            p.write_text("timestamp,bid,ask\n2024-01-15T13:00:00+01:00,1,1.01\n2024-01-15T12:01:00+00:00,1,1.01\n")
            quotes,_=import_csv(p)
            self.assertEqual(len(quotes),2)
            self.assertEqual(quotes[0].time.isoformat(),"2024-01-15T12:00:00+00:00")
    def test_naive_rejected(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"2024/01/quotes.csv"
            p.parent.mkdir(parents=True)
            p.write_text("timestamp,bid,ask\n2024-01-15T12:00:00,1,1.01\n")
            with self.assertRaisesRegex(ValueError, "explicit timezone required"):
                import_csv(p)
