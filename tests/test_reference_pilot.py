"""Generated BI5 and QDM-shaped fixtures only."""
import lzma
from datetime import date, datetime, timedelta, timezone
from decimal import localcontext
from unittest import TestCase
from unittest.mock import patch

from autotrader.history import RECORD
from autotrader.reference_pilot import PILOT_DAYS, compare_synthetic_day


def fixture(day=PILOT_DAYS[0]):
    start = datetime.combine(day, datetime.min.time(), timezone.utc)
    rows, hours = [], []
    for i in range(24):
        hour = start + timedelta(hours=i)
        # Same timestamp, distinct prices and repeated exact quote.
        specs = [(0, 110002, 110000), (0, 110003, 110001), (0, 110002, 110000),
                 (3599999, 110004, 110002)]
        payload = lzma.compress(b"".join(RECORD.pack(ms, ask, bid, 1., 2.)
                                         for ms, ask, bid in specs))
        hours.append((hour, payload))
        for ms, ask, bid in specs:
            stamp = hour + timedelta(milliseconds=ms)
            fmt = lambda p: f"{p//100000}.{p%100000:05d}"
            rows.append((stamp.strftime("%Y%m%d %H:%M:%S.%f")[:-3],
                         fmt(bid), fmt(ask), "7.25"))
    return rows, tuple(hours)


class PilotTests(TestCase):
    def test_all_frozen_days_match_without_qualification(self):
        for day in PILOT_DAYS:
            rows, hours = fixture(day)
            result = compare_synthetic_day(day, rows, hours)
            self.assertEqual(result["matched_rows"], 96)
            self.assertEqual(result["same_timestamp_rows"], 48)
            self.assertTrue(result["supplied_quote_parity"])
            for key in ("volume_parity_verified", "independent_source_authenticated",
                        "dataset_provenance_verified", "timezone_qualified",
                        "calendar_reconciled", "research_authorized", "trading_authorized"):
                self.assertIs(result[key], False)

    def test_missing_or_extra_same_timestamp_row_rejected(self):
        rows, hours = fixture()
        for altered in (rows[:1]+rows[2:], rows[:1]+[rows[0]]+rows[1:]):
            with self.assertRaisesRegex(ValueError, "parity mismatch"):
                compare_synthetic_day(PILOT_DAYS[0], altered, hours)

    def test_reordering_same_timestamp_rejected(self):
        rows, hours = fixture()
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaisesRegex(ValueError, "parity mismatch"):
            compare_synthetic_day(PILOT_DAYS[0], rows, hours)

    def test_shifted_timestamp_and_changed_price_rejected(self):
        rows, hours = fixture()
        for changed in ((rows[0][0][:-3]+"001", *rows[0][1:]),
                        (rows[0][0], "1.10001", *rows[0][2:])):
            with self.assertRaises(ValueError):
                compare_synthetic_day(PILOT_DAYS[0], [changed]+rows[1:], hours)

    def test_hour_preflight_before_any_row_or_decode(self):
        rows, hours = fixture()
        def forbidden():
            self.fail("row read before admission")
            yield
        for altered in (hours[:-1], hours[:1]+hours[:23],
                        hours[:23]+((hours[-1][0], b""),)):
            with patch("autotrader.reference_pilot.decode_hour") as decoder:
                with self.assertRaises(ValueError):
                    compare_synthetic_day(PILOT_DAYS[0], forbidden(), altered)
                decoder.assert_not_called()

    def test_wrong_or_reserved_day_rejected_before_consumption(self):
        rows, hours = fixture()
        with patch("autotrader.reference_pilot.decode_hour") as decoder:
            for day in (date(2025, 1, 1), date(2024, 1, 1)):
                with self.assertRaises(ValueError):
                    compare_synthetic_day(day, rows, hours)
            decoder.assert_not_called()

    def test_malformed_reference_payload_rejected(self):
        rows, hours = fixture()
        with self.assertRaises(lzma.LZMAError):
            compare_synthetic_day(PILOT_DAYS[0], rows,
                                  ((hours[0][0], b"not-bi5"),)+hours[1:])

    def test_ambient_decimal_precision_does_not_change_parity(self):
        rows, hours = fixture()
        with localcontext() as ctx:
            ctx.prec = 2
            r = compare_synthetic_day(PILOT_DAYS[0], rows, hours)
            self.assertEqual(ctx.prec, 2)
            self.assertEqual(r["matched_rows"], 96)

    def test_cross_day_row_invalid_volume_and_fractional_point_rejected(self):
        rows, hours = fixture()
        for changed in (("20161204 23:59:59.999", *rows[0][1:]),
                        (*rows[0][:3], "NaN"), (rows[0][0], "1.100001", *rows[0][2:])):
            with self.assertRaises(ValueError):
                compare_synthetic_day(PILOT_DAYS[0], [changed]+rows[1:], hours)

    def test_empty_decoded_hour_is_not_inferred_closure(self):
        rows, hours = fixture()
        with self.assertRaises(ValueError):
            compare_synthetic_day(PILOT_DAYS[0], rows,
                                  ((hours[0][0], lzma.compress(b"")),)+hours[1:])

    def test_row_limit_fails_closed(self):
        rows, hours = fixture()
        with patch("autotrader.reference_pilot.MAX_ROWS", 3):
            with self.assertRaisesRegex(ValueError, "row limit"):
                compare_synthetic_day(PILOT_DAYS[0], rows, hours)
