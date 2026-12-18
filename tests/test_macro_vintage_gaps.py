"""Provider unavailability regression tests; no network."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

from autotrader import macro_acquisition as http
from autotrader import macro_batch as batch
from test_macro_batch import acquire, KEY


def reject(message, code=400):
    def opener(url, **kwargs):
        raise HTTPError(url, code, "fixture", {},
                        io.BytesIO(json.dumps({"error_code": code, "error_message": message}).encode()))
    return opener


class VintageGapTests(unittest.TestCase):
    def test_exact_provider_error_is_safe_typed_gap(self):
        with self.assertRaises(http.VintageUnavailable) as cm:
            http.fetch("series/observations",
                       {"offset": 0, "realtime_start": "2017-01-01", "realtime_end": "2017-03-31"},
                       KEY, opener=reject(http._ALFRED_UNAVAILABLE))
        self.assertNotIn(KEY, str(cm.exception))

    def test_other_http_400_stays_fatal(self):
        with self.assertRaises(http.AcquisitionError) as cm:
            http.fetch("series/observations",
                       {"offset": 0, "realtime_start": "2017-01-01", "realtime_end": "2017-03-31"},
                       KEY, opener=reject("Bad Request. Invalid api_key: " + KEY))
        self.assertNotIsInstance(cm.exception, http.VintageUnavailable)
        self.assertNotIn(KEY, str(cm.exception))

    def test_mid_pagination_error_is_not_a_gap(self):
        with self.assertRaises(http.AcquisitionError) as cm:
            http.fetch("series/observations",
                       {"offset": 1000, "realtime_start": "2017-01-01", "realtime_end": "2017-03-31"},
                       KEY, opener=reject(http._ALFRED_UNAVAILABLE))
        self.assertNotIsInstance(cm.exception, http.VintageUnavailable)

    def test_gap_preserves_completed_and_continues(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "macro"
            calls = []
            def collect(sid, key, start, end):
                calls.append(sid)
                if sid == "ECBDFR":
                    raise http.VintageUnavailable("fixture")
                return acquire(sid, key, start, end)
            options = dict(acquire=collect, sleeper=lambda _: None, emit=lambda _: None)
            pilot = batch.run(root, KEY, **options)
            self.assertEqual(pilot["completed"], 2)
            self.assertEqual(pilot["accounted_for"], 3)
            self.assertFalse(pilot["all_series_acquired"])
            self.assertFalse((root / "pilot-2017-q1/ECBDFR.json").exists())
            self.assertTrue((root / "pilot-2017-q1/ECBDFR.unavailable.json").is_file())
            calls.clear()
            self.assertEqual(batch.run(root, KEY, **options), pilot)
            self.assertEqual(calls, [])
            full = batch.run(root, KEY, "full", **options)
            self.assertEqual(full["completed"], 19)
            self.assertEqual(full["accounted_for"], 20)
            self.assertFalse(full["research_accepted"])
            self.assertEqual(calls, list(batch.CATALOGUE))

    def test_generic_failure_stops_no_gap_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "macro"
            def collect(sid, key, start, end):
                if sid == "ECBDFR":
                    raise http.AcquisitionError("FRED HTTP status 400")
                return acquire(sid, key, start, end)
            with self.assertRaises(http.AcquisitionError):
                batch.run(root, KEY, acquire=collect, sleeper=lambda _: None, emit=lambda _: None)
            self.assertTrue((root / "pilot-2017-q1/FEDFUNDS.json").is_file())
            self.assertFalse((root / "pilot-2017-q1/ECBDFR.unavailable.json").exists())

    def test_missing_core_pilot_cannot_enable_full(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "macro"
            def collect(sid, key, start, end):
                if sid == "CPIAUCSL":
                    raise http.VintageUnavailable("fixture")
                return acquire(sid, key, start, end)
            with self.assertRaisesRegex(http.AcquisitionError, "successful FEDFUNDS and CPIAUCSL"):
                batch.run(root, KEY, acquire=collect, sleeper=lambda _: None, emit=lambda _: None)
            with self.assertRaisesRegex(http.AcquisitionError, "successful FEDFUNDS and CPIAUCSL"):
                batch.run(root, KEY, "full", acquire=lambda *a, **kw: self.fail("network called"))

    def test_conflicting_gap_and_data_rejected_before_acquisition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "macro"
            batch.run(root, KEY, acquire=acquire, sleeper=lambda _: None, emit=lambda _: None)
            gap = root / "pilot-2017-q1/ECBDFR.unavailable.json"
            gap.write_text("{}")
            with self.assertRaisesRegex(http.AcquisitionError, "conflicting"):
                batch.run(root, KEY, acquire=lambda *a, **kw: self.fail("network called"))
