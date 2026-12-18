import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader import macro_bulk as bulk, macro_batch as batch
from autotrader.macro_acquisition import AcquisitionError

KEY = "a" * 32

def row(day="2017-01-01", lo="2017-02-01", hi="2017-03-31", value="1"):
    return dict(date=day, realtime_start=lo, realtime_end=hi, value=value)

def fixture(rows):
    def get(endpoint, params, key):
        off, limit = params["offset"], params["limit"]
        echo = {k: v for k,v in params.items() if k != "series_id"}
        return dict(echo, file_type="json", count=len(rows),
                    observations=rows[off:off+limit])
    return get

def acquire(series, key, start, end):
    return bulk.collect(series, key, start=start, end=end,
                        get=fixture([row(day="2017-01-07" if series == "ICSA" else "2017-01-01", value="-0.4" if series == "ECBDFR" else "1")]),
                        sleeper=lambda _: None)

class BulkTests(unittest.TestCase):
    def test_two_pages_and_signed_value(self):
        rows = [row(value="-0.4"), row(day="2017-01-02", value="-0.5")]
        with patch.object(bulk, "PAGE", 1):
            pauses = []
            result = bulk.collect("ECBDFR", KEY, get=fixture(rows), sleeper=pauses.append)
        self.assertEqual(result["observations"], rows)
        self.assertEqual(pauses, [1])
        self.assertFalse(result["manifest"]["intraday_eligible"])

    def test_bad_window_before_network(self):
        with self.assertRaises(AcquisitionError):
            bulk.collect("FEDFUNDS", KEY, end=date(2025, 1, 1),
                         get=lambda *a: self.fail("network accessed"))

    def test_overlap_and_malformed_envelope(self):
        with self.assertRaisesRegex(AcquisitionError, "overlapping"):
            bulk.collect("FEDFUNDS", KEY, get=fixture([row(), row()]))
        with self.assertRaisesRegex(AcquisitionError, "envelope"):
            bulk.collect("FEDFUNDS", KEY, get=lambda *a: {})

    def test_reserved_response_row(self):
        with self.assertRaises(AcquisitionError):
            bulk.collect("FEDFUNDS", KEY, get=fixture([row(hi="2025-01-01")]))

class BatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "macro"
        self.events = []

    def run_batch(self, fn=acquire):
        return batch.run(self.root, KEY, acquire=fn,
                         sleeper=lambda _: None, emit=self.events.append)

    def test_resume_after_failure(self):
        def interrupt(series, key, start, end):
            if series == "ECBDFR":
                raise AcquisitionError("fixture interruption")
            return acquire(series,key,start,end)
        with self.assertRaises(AcquisitionError):
            self.run_batch(interrupt)
        path = self.root / "pilot-2017-q1/FEDFUNDS.json"
        before = path.read_bytes()
        calls = []
        def resume(series,key,start,end):
            calls.append(series)
            return acquire(series,key,start,end)
        result = self.run_batch(resume)
        self.assertEqual(calls, ["ECBDFR","CPIAUCSL"])
        self.assertEqual(result["completed"],3)
        self.assertEqual(path.read_bytes(),before)

    def test_reuse_without_network(self):
        result = self.run_batch()
        self.assertEqual(self.run_batch(lambda *a, **kw: self.fail("network called")), result)

    def test_tamper_fails_before_network(self):
        self.run_batch()
        p = self.root / "pilot-2017-q1/ECBDFR.json"
        data = json.loads(p.read_text())
        data["observations"][0]["value"] = "-99"
        p.write_text(json.dumps(data))
        with self.assertRaisesRegex(AcquisitionError, "checksum"):
            self.run_batch(lambda *a, **kw: self.fail("network called"))

    def test_reject_scope_mismatch(self):
        result = acquire("FEDFUNDS", KEY, date(2017,1,1), date(2017,3,31))
        with self.assertRaises(AcquisitionError):
            batch.verify(result,"FEDFUNDS",date(2015,1,1),date(2024,12,31))

    def test_symlink_output_rejected(self):
        self.root.symlink_to(self.tmp.name, target_is_directory=True)
        with self.assertRaises(AcquisitionError):
            self.run_batch(lambda *a, **kw: self.fail("network called"))

    def test_concurrent_lock(self):
        self.root.mkdir(mode=0o700)
        folder = self.root / "pilot-2017-q1"
        folder.mkdir(mode=0o700)
        with batch.batch_lock(self.root):
            with self.assertRaises(BlockingIOError):
                self.run_batch(lambda *a, **kw: self.fail("network called"))

    def test_invalid_key_before_storage(self):
        with self.assertRaises(AcquisitionError):
            batch.run(self.root, "invalid", acquire=lambda *a,**kw: self.fail("network called"))
        self.assertFalse(self.root.exists())

    def test_full_requires_pilot(self):
        with self.assertRaisesRegex(AcquisitionError, "pilot required"):
            batch.run(self.root, KEY, "full", acquire=lambda *a, **kw: self.fail("network called"))

    def test_summary_immutable_and_reconciled(self):
        self.run_batch()
        p = self.root / "pilot-2017-q1/acquisition_manifest.json"
        self.assertEqual(json.loads(p.read_text())["completed"], 3)
        p.write_text("{}")
        with self.assertRaisesRegex(AcquisitionError, "manifest mismatch"):
            self.run_batch(lambda *a, **kw: self.fail("network called"))

    def test_full_after_pilot_collects_all_series(self):
        self.run_batch()
        calls = []
        def record(series, key, start, end):
            calls.append(series)
            return acquire(series, key, start, end)
        summary = batch.run(self.root, KEY, "full", acquire=record,
                            sleeper=lambda _: None, emit=self.events.append)
        self.assertEqual(calls, list(batch.CATALOGUE))
        self.assertEqual(summary["completed"], 20)
