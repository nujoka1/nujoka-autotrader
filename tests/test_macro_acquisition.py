import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from autotrader import macro_acquisition as m


def row(day="2017-01-01", lo="2017-02-01", hi="2017-03-01", value="123.4"):
    return dict(date=day, realtime_start=lo, realtime_end=hi, value=value)


def fixture(rows):
    def get(endpoint, params, key):
        offset = params["offset"]
        return dict(count=len(rows), offset=offset,
                    observations=rows[offset:offset + params["limit"]])
    return get


class MacroTests(unittest.TestCase):
    def test_collection_preserves_intervals_and_missing(self):
        rows = [row(), row(lo="2017-03-02", hi="2017-04-01", value=".")]
        result = m.collect("dummy", get=fixture(rows))
        info = result["manifest"]
        self.assertEqual(info["rows"], 2)
        self.assertEqual(info["missing_values"], 1)
        self.assertEqual(info["observations_sha256"],
                         hashlib.sha256(m.canonical(rows)).hexdigest())
        self.assertIsNone(info["availability_timestamp"])
        self.assertFalse(info["intraday_eligible"])
        self.assertFalse(info["research_accepted"])

    def test_paginated(self):
        with patch.object(m, "PAGE", 1):
            rows = [row(), row(day="2017-02-01")]
            self.assertEqual(m.collect("dummy", get=fixture(rows))["observations"], rows)

    def test_restricted_dates_rejected_before_network(self):
        def forbidden(*args):
            self.fail("network called")
        with self.assertRaises(m.AcquisitionError):
            m.collect("dummy", end=date(2025, 1, 1), get=forbidden)

    def test_bad_rows(self):
        for rows in ([row(), row()], [row(value="NaN")],
                     [row(hi="2025-01-01")], [row(value=".")],
                     [row(), row(lo="2017-02-20", hi="2017-03-20")]):
            with self.subTest(rows=rows), self.assertRaises(m.AcquisitionError):
                m.collect("dummy", get=fixture(rows))

    def test_inconsistent_pagination(self):
        def bad(endpoint, params, key):
            return dict(count=2, offset=0, observations=[row()])
        with self.assertRaises(m.AcquisitionError):
            m.collect("dummy", get=bad)

    def test_empty_response(self):
        with self.assertRaises(m.AcquisitionError):
            m.collect("dummy", get=fixture([]))

    def test_http_errors_redact_secret(self):
        key = "a" * 32
        def fail(url, **kwargs):
            raise HTTPError(url, 401, "unauthorized", {}, None)
        with self.assertRaises(m.AcquisitionError) as exc:
            m.fetch("series/observations", {}, key, opener=fail)
        self.assertNotIn(key, str(exc.exception))

    def test_retries_bounded(self):
        calls = []
        def fail(url, **kwargs):
            calls.append(1)
            raise URLError(url)
        with self.assertRaises(m.AcquisitionError):
            m.fetch("series/observations", {}, "a"*32, opener=fail, sleeper=lambda _: None)
        self.assertEqual(len(calls), 3)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.json"
            m.publish(path, {"value": 1})
            with self.assertRaises(FileExistsError):
                m.publish(path, {"value": 2})
            self.assertEqual(json.loads(path.read_text()), {"value": 1})
            self.assertEqual(list(Path(d).iterdir()), [path])


if __name__ == "__main__":
    unittest.main()
