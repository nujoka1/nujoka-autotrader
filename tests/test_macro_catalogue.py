import unittest
from datetime import date
from autotrader.macro_catalogue import CATALOGUE, qualify

def row(value="1", observed="2017-01-01"):
    return dict(date=observed, realtime_start="2017-02-01",
                realtime_end="2017-03-01", value=value)

class CatalogueTests(unittest.TestCase):
    def test_count(self):
        self.assertEqual(len(CATALOGUE), 20)

    def test_signed(self):
        for sid in ("ECBDFR", "T10Y2Y", "DCOILWTICO"):
            self.assertEqual(qualify(sid, row("-1"))["value"], "-1")

    def test_positive(self):
        for value in ("0", "-1", "NaN", "Infinity", "1e3"):
            with self.assertRaises(ValueError):
                qualify("CPIAUCSL", row(value))

    def test_missing(self):
        for sid in CATALOGUE:
            observed = "2017-01-07" if sid == "ICSA" else "2017-01-01"
            self.assertEqual(qualify(sid, row(".", observed))["value"], ".")

    def test_frequency(self):
        for sid, observed in (("GDPC1", "2017-02-01"),
                              ("PAYEMS", "2017-01-02"),
                              ("ICSA", "2017-01-01")):
            with self.assertRaises(ValueError):
                qualify(sid, row(observed=observed))

    def test_restricted(self):
        for field in ("date", "realtime_start", "realtime_end"):
            bad = row()
            bad[field] = "2025-01-01"
            with self.assertRaises(ValueError):
                qualify("FEDFUNDS", bad)
        with self.assertRaises(ValueError):
            qualify("FEDFUNDS", row(), end=date(2025, 1, 1))

    def test_unknown(self):
        with self.assertRaises(ValueError):
            qualify("UNKNOWN", row())

    def test_nonnegative(self):
        with self.assertRaises(ValueError):
            qualify("UNRATE", row("-1"))

    def test_warmup(self):
        item = dict(date="2015-01-01", realtime_start="2015-02-01",
                    realtime_end="2015-03-01", value="1")
        self.assertEqual(qualify("FEDFUNDS", item), item)
