import hashlib
import http.client
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stderr
from urllib.error import HTTPError, URLError

from autotrader import macro_acquisition as m


def row(day="2017-01-01", lo="2017-02-01", hi="2017-03-01", value="123.4"):
    return dict(date=day, realtime_start=lo, realtime_end=hi, value=value)


def envelope(params, rows, count=None):
    echo = {k: v for k, v in params.items() if k != "series_id"}
    return dict(echo, file_type="json", order_by="observation_date",
                count=len(rows) if count is None else count, observations=rows)


def fixture(rows):
    def get(endpoint, params, key):
        offset = params["offset"]
        return envelope(params, rows[offset:offset + params["limit"]], len(rows))
    return get


class MacroTests(unittest.TestCase):
    def test_collection_preserves_intervals_and_missing(self):
        rows = [row(), row(lo="2017-03-02", hi="2017-04-01", value=".")]
        result = m.collect("dummy", get=fixture(rows))
        info = result["manifest"]
        self.assertEqual(info["rows"], 2)
        self.assertEqual(info["unique_observation_months"], 1)
        self.assertEqual(info["provider_reported_count"], 2)
        self.assertEqual(info["schema_version"], 2)
        self.assertFalse(info["vintage_completeness_verified"])
        self.assertEqual(info["missing_values"], 1)
        self.assertEqual(info["observations_sha256"],
                         hashlib.sha256(m.canonical(rows)).hexdigest())
        self.assertIsNone(info["availability_timestamp"])
        self.assertFalse(info["intraday_eligible"])
        self.assertFalse(info["research_accepted"])

    def test_paginated(self):
        with patch.object(m, "PAGE", 1):
            rows = [row(), row(day="2017-02-01")]
            pauses = []
            self.assertEqual(m.collect("dummy", get=fixture(rows),
                                       sleeper=pauses.append)["observations"], rows)
            self.assertEqual(pauses, [m.PAGE_PAUSE_SECONDS])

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
            return envelope(params, [row()], 2)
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


    def test_envelope_matches_query(self):
        for key, value in (
            ("realtime_end", "2025-01-01"), ("units", "pc1"),
            ("output_type", True), ("sort_order", "desc"),
            ("limit", 999), ("observation_start", "1900-01-01"),
            ("file_type", "xml"), ("order_by", "value"),
        ):
            def wrong(endpoint, params, token):
                result = envelope(params, [row()])
                result[key] = value
                return result
            with self.subTest(key=key), self.assertRaisesRegex(
                m.AcquisitionError, "requested window"
            ):
                m.collect("dummy", get=wrong)

    def test_bad_cpi_values_and_month_chronology(self):
        for invalid in (
            row(day="2017-01-02"), row(day="2017-03-01"),
            row(value="-1"), row(value="0"), row(value="1e99999"),
            row(value=" 1 "), row(value="1_000"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(m.AcquisitionError):
                m.collect("dummy", get=fixture([invalid]))

    def test_decreasing_dates_across_pages(self):
        with patch.object(m, "PAGE", 1):
            with self.assertRaisesRegex(m.AcquisitionError, "nonmonotonic"):
                m.collect("dummy", get=fixture([row(day="2017-02-01"), row()]),
                          sleeper=lambda _: None)

    def test_429_respects_backoff(self):
        delays = []
        calls = []
        def rate_limited(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise HTTPError(url, 429, "rate limited", {"Retry-After": "30"}, None)
            return io.BytesIO(b'{"ok": true}')
        self.assertEqual(m.fetch("series/observations", {}, "a"*32,
                                 opener=rate_limited, sleeper=delays.append),
                         {"ok": True})
        self.assertEqual(delays, [60])

    def test_long_retry_after_defers_request(self):
        def fail(url, **kwargs):
            raise HTTPError(url, 429, "rate limited", {"Retry-After": "120"}, None)
        with self.assertRaisesRegex(m.AcquisitionError, "later retry"):
            m.fetch("series/observations", {}, "a"*32, opener=fail,
                    sleeper=lambda _: self.fail("unexpected immediate retry"))

    def test_truncated_transport_failure_is_bounded(self):
        calls = []
        def fail(url, **kwargs):
            calls.append(1)
            raise http.client.IncompleteRead(b"partial", 100)
        with self.assertRaisesRegex(m.AcquisitionError, "connection failed"):
            m.fetch("series/observations", {}, "a"*32, opener=fail, sleeper=lambda _: None)
        self.assertEqual(len(calls), 3)

    def test_invalid_json_rejected(self):
        for raw in (b'{"x": 1, "x": 2}', b'{"x": NaN}', b'{'):
            with self.subTest(raw=raw), self.assertRaisesRegex(m.AcquisitionError, "API JSON"):
                m.fetch("series/observations", {}, "a"*32,
                        opener=lambda *args, **kwargs: io.BytesIO(raw))

    def test_response_size_limit(self):
        with patch.object(m, "MAX_BYTES", 10):
            with self.assertRaisesRegex(m.AcquisitionError, "response size"):
                m.fetch("series/observations", {}, "a"*32,
                        opener=lambda *args, **kwargs: io.BytesIO(b" " * 11))

    def test_cli_no_network_for_existing_or_unapproved_destination(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            staging = root / "data" / "macro_staging"
            staging.mkdir(parents=True)
            existing = staging / "existing.json"
            existing.write_text("keep")
            with patch("pathlib.Path.cwd", return_value=root), patch.object(
                m, "collect", side_effect=AssertionError("network should not run")
            ):
                for target in (existing, root / "data" / "warehouse.json"):
                    with patch("sys.argv", ["macro", "--output", str(target)]), redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit):
                            m.main()
            self.assertEqual(existing.read_text(), "keep")

    def test_invalid_key_never_connects(self):
        for key in (None, "", "invalid"):
            with self.subTest(key=key), self.assertRaisesRegex(m.AcquisitionError, "FRED_API_KEY"):
                m.fetch("series/observations", {}, key,
                        opener=lambda *a, **k: self.fail("unexpected network call"))

    def test_staging_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            outside = root / "warehouse"
            outside.mkdir()
            (root / "data" / "macro_staging").symlink_to(outside, target_is_directory=True)
            with patch("pathlib.Path.cwd", return_value=root), patch.object(
                m, "collect", side_effect=AssertionError("network should not run")
            ), patch("sys.argv", ["macro", "--output", str(root / "data/macro_staging/out.json")]), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    m.main()
            self.assertEqual(list(outside.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
