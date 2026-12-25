import unittest
from datetime import datetime
from autotrader.structural_units import price_points, timestamp, MAX_POINTS


class StructuralUnitsTests(unittest.TestCase):
    def test_scales(self):
        for symbol in ("EURUSD", "GBPUSD", "AUDUSD", "USDCHF", "USDCAD"):
            self.assertEqual(price_points(symbol, "1.23456"), 123456)
        for symbol in ("USDJPY", "XAUUSD"):
            self.assertEqual(price_points(symbol, "123.456"), 123456)

    def test_trailing_zero(self):
        self.assertEqual(price_points("EURUSD", "1.23456000"), 123456)

    def test_invalid_prices(self):
        for value in ("0", "-1", "+1", "1e0", "NaN", "Inf", "1.000001", " 1", "1.", ".1", "１", "9"*33):
            with self.subTest(value=value), self.assertRaises(ValueError):
                price_points("EURUSD", value)

    def test_int64_boundary(self):
        self.assertEqual(price_points("EURUSD", "92233720368547.75807"), MAX_POINTS)
        with self.assertRaises(ValueError):
            price_points("EURUSD", "92233720368547.75808")

    def test_unknown_symbol(self):
        with self.assertRaises(ValueError):
            price_points("UNKNOWN", "1")

    def test_timestamp(self):
        self.assertEqual(timestamp("20240229 23:59:59.123"), datetime(2024, 2, 29, 23, 59, 59, 123000))

    def test_invalid_timestamp(self):
        for value in ("20230229 00:00:00.000", "20240101 24:00:00.000", "20240101 00:00:00.1", "20240101 00:00:00.000Z"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                timestamp(value)
