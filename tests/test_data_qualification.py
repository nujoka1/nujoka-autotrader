"""Invented same-provider reference fixtures; no real market-data access."""
import hashlib
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import localcontext
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from autotrader import data_qualification as q
from autotrader.qdm_bulk import validate


class DataQualificationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.first, self.last = date(2017, 3, 1), date(2017, 3, 31)
        self.fixture_paths()
        self.t = datetime(2017, 3, 12, 7, tzinfo=timezone.utc)
        self.write_ticks([(self.t, "1.10001", "1.10002", "1")],
                         [(self.t, 110001, 110002, 1)])
        self.write_calendar([(self.t, self.t+timedelta(minutes=1))])

    def fixture_paths(self):
        ym = self.first.strftime("%Y/%m")
        self.raw, self.ref, self.cal = (self.root/name/ym for name in ("raw", "reference", "calendar"))
        for path in (self.raw, self.ref, self.cal):
            path.mkdir(parents=True)
        self.rm, self.rf, self.cm = self.raw/"manifest.json", self.ref/"manifest.json", self.cal/"calendar.json"
        self.source, self.refsource = self.raw/"ticks.csv", self.ref/"ticks-utc.csv"

    @staticmethod
    def utc(t):
        return t.strftime("%Y-%m-%dT%H:%M:%S.")+f"{t.microsecond//1000:03d}Z"

    def write_ticks(self, primary, reference):
        self.source.write_text("DateTime,Bid,Ask,Volume\n"+"".join(
            f"{t.strftime('%Y%m%d %H:%M:%S.')}{t.microsecond//1000:03d},{b},{a},{v}\n"
            for t,b,a,v in primary))
        self.rm.write_text(json.dumps({"start": str(self.first), "end_inclusive": str(self.last),
                                      "validation": validate(self.source, self.first, self.last)}))
        self.refsource.write_text(",".join(q.REFERENCE_HEADER)+"\n"+"".join(
            f"{self.utc(t)},{b},{a},{v}\n" for t,b,a,v in reference))
        self.write_ref_manifest(len(reference))

    def write_ref_manifest(self, n):
        self.rf.write_text(json.dumps({"schema": q.REFERENCE_SCHEMA, "provider": q.PROVIDER,
                                       "start": str(self.first), "end_inclusive": str(self.last),
                                       "timezone": "UTC", "price_scale": 100000, "rows": n,
                                       "sha256": hashlib.sha256(self.refsource.read_bytes()).hexdigest()}))

    def write_calendar(self, opens, zone="America/New_York"):
        start, end = q._month_bounds(self.first, self.last)
        tz = ZoneInfo(zone)
        windows = []
        def add(a, b, state):
            if a == b:
                return
            windows.append({"start_utc": self.utc(a), "end_utc": self.utc(b),
                            "local_start": a.astimezone(tz).isoformat(timespec="seconds"),
                            "local_end": b.astimezone(tz).isoformat(timespec="seconds"),
                            "state": state, "reason": "session" if state == "open" else "other_documented_closure"})
        cursor = start
        for a,b in opens:
            add(cursor, a, "closed")
            add(a,b,"open")
            cursor = b
        add(cursor,end,"closed")
        self.cm.write_text(json.dumps({"schema": q.CALENDAR_SCHEMA, "provider": q.PROVIDER,
                                       "start": str(self.first), "end_inclusive": str(self.last),
                                       "local_zone": zone, "windows": windows}))

    def audit(self):
        return q.qualify_synthetic_month(self.raw, self.ref, self.cal, self.first, self.last)

    def alter(self, path, func):
        value = json.loads(path.read_text())
        func(value)
        path.write_text(json.dumps(value))

    def test_consistent_synthetic_result_is_not_real_qualification(self):
        result = self.audit()
        self.assertEqual(result["status"], "synthetic_consistent")
        self.assertEqual(result["ticks"], 1)
        self.assertTrue(result["supplied_reference_row_parity"])
        self.assertTrue(result["supplied_calendar_checked"])
        for key in ("independent_source_authenticated", "timezone_qualified",
                    "source_count_independently_verified", "calendar_reconciled",
                    "warehouse_row_parity_verified", "research_accepted", "trading_authorized"):
            self.assertIs(result[key], False)
        paths = {"raw_manifest":self.rm,"raw_csv":self.source,"reference_manifest":self.rf,
                 "reference_csv":self.refsource,"calendar":self.cm}
        self.assertEqual(result["fingerprints"], {k:hashlib.sha256(v.read_bytes()).hexdigest()
                                                 for k,v in paths.items()})

    def test_shifted_timestamp_rejected_even_with_equal_counts_prices(self):
        self.write_ticks([(self.t, "1.10001", "1.10002", "1")],
                         [(self.t-timedelta(hours=1), 110001, 110002, 1)])
        with self.assertRaisesRegex(ValueError, "UTC reference row parity"):
            self.audit()

    def test_changed_bid_ask_or_volume_rejected(self):
        for row in ((self.t,110000,110002,1),(self.t,110001,110003,1),
                    (self.t,110001,110002,2)):
            with self.subTest(row=row):
                self.write_ticks([(self.t, "1.10001", "1.10002", "1")], [row])
                with self.assertRaisesRegex(ValueError, "row parity"):
                    self.audit()

    def test_missing_reference_row_detected_despite_same_minute_coverage(self):
        second = self.t+timedelta(milliseconds=1)
        self.write_ticks([(self.t,"1.10001","1.10002","1"),(second,"1.10001","1.10002","1")],
                         [(self.t,110001,110002,1)])
        with self.assertRaisesRegex(ValueError, "row parity"):
            self.audit()

    def test_extra_reference_row_detected(self):
        self.write_ticks([(self.t,"1.10001","1.10002","1")],
                         [(self.t,110001,110002,1),(self.t+timedelta(milliseconds=1),110001,110002,1)])
        with self.assertRaisesRegex(ValueError, "row parity"):
            self.audit()

    def test_equal_timestamp_distinct_quotes_preserved_in_order(self):
        rows = [(self.t,"1.10001","1.10002","1"),(self.t,"1.10002","1.10003","2")]
        reference = [(self.t,110001,110002,1),(self.t,110002,110003,2)]
        self.write_ticks(rows, reference)
        result = self.audit()
        self.assertEqual(result["same_timestamp_rows"], 1)
        self.assertEqual(result["exact_duplicate_rows"], 0)
        self.assertEqual(result["status"], "synthetic_consistent")
        self.write_ticks(rows, list(reversed(reference)))
        with self.assertRaisesRegex(ValueError, "row parity"):
            self.audit()

    def test_exact_duplicate_nonadjacent_same_timestamp_flagged_not_removed(self):
        self.write_ticks([(self.t,"1.10001","1.10002","1"),(self.t,"1.10002","1.10003","2"),
                          (self.t,"1.10001","1.10002","1")],
                         [(self.t,110001,110002,1),(self.t,110002,110003,2),(self.t,110001,110002,1)])
        before = self.source.read_bytes()
        result = self.audit()
        self.assertEqual(result["exact_duplicate_rows"], 1)
        self.assertEqual(result["ticks"], 3)
        self.assertEqual(result["status"], "quarantine_review_required")
        self.assertIn("exact_duplicate_rows_need_review", result["issues"])
        self.assertEqual(self.source.read_bytes(), before)

    def test_missing_open_minutes_and_closed_ticks_report_exact_intervals(self):
        self.write_calendar([(self.t+timedelta(minutes=1), self.t+timedelta(minutes=4))])
        result = self.audit()
        m = q._minute(self.t)
        self.assertEqual(result["missing_open_intervals"], [[m+1,m+4]])
        self.assertEqual(result["closed_tick_intervals"], [[m,m+1]])
        self.assertEqual(result["status"], "quarantine_review_required")
        self.assertFalse(result["calendar_reconciled"])

    def test_spring_forward_boundary_requires_correct_local_offset(self):
        self.write_calendar([(self.t-timedelta(minutes=1), self.t+timedelta(minutes=1))])
        self.assertEqual(self.audit()["calendar_zone"], "America/New_York")
        self.alter(self.cm, lambda c:c["windows"][1].update(local_end="2017-03-12T02:01:00-05:00"))
        with patch.object(q, "_rows", side_effect=AssertionError("ticks opened")), \
             self.assertRaisesRegex(ValueError, "DST/local offset"):
            self.audit()

    def test_fall_back_repeated_local_hour_uses_distinct_offsets(self):
        self.first, self.last = date(2017,11,1),date(2017,11,30)
        self.fixture_paths()
        t = datetime(2017,11,5,6,tzinfo=timezone.utc)
        self.write_ticks([(t,"1.10001","1.10002","1")],[(t,110001,110002,1)])
        self.write_calendar([(t-timedelta(hours=1),t+timedelta(minutes=1))])
        calendar = json.loads(self.cm.read_text())
        self.assertEqual(calendar["windows"][1]["local_start"], "2017-11-05T01:00:00-04:00")
        self.assertEqual(calendar["windows"][1]["local_end"], "2017-11-05T01:01:00-05:00")
        self.audit()
        self.alter(self.cm, lambda c:c["windows"][1].update(local_end="2017-11-05T01:01:00-04:00"))
        with self.assertRaisesRegex(ValueError, "DST/local offset"):
            self.audit()

    def test_calendar_gap_overlap_and_incomplete_month_rejected(self):
        for change in (lambda c:c["windows"].pop(0),
                       lambda c:c["windows"].pop(),
                       lambda c:c["windows"][1].update(start_utc=c["windows"][0]["start_utc"])):
            with self.subTest(change=change):
                self.write_calendar([(self.t,self.t+timedelta(minutes=1))])
                self.alter(self.cm, change)
                with self.assertRaisesRegex(ValueError, "calendar"):
                    self.audit()

    def test_no_inferred_saturday_or_rollover_exemption(self):
        # Explicit supplied open/closed windows, not weekday heuristics.
        t = datetime(2017,3,4,0,tzinfo=timezone.utc)
        self.write_ticks([(t,"1.10001","1.10002","1")],[(t,110001,110002,1)])
        self.write_calendar([(t,t+timedelta(minutes=1))])
        self.assertEqual(self.audit()["status"], "synthetic_consistent")
        self.alter(self.cm, lambda c:c["windows"][0].update(reason="rollover"))
        self.assertEqual(self.audit()["status"], "synthetic_consistent")

    def test_manifest_interval_mismatch_rejected_before_tick_hash(self):
        self.alter(self.rf, lambda m:m.update(start="2017-04-01"))
        with patch.object(q, "sha", side_effect=AssertionError("tick hash opened")), \
             self.assertRaisesRegex(ValueError, "manifest interval"):
            self.audit()

    def test_raw_manifest_embedded_out_of_month_timestamp_denied_before_access(self):
        self.alter(self.rm, lambda m:m["validation"].update(first="2025-01-01T00:00:00"))
        with patch.object(q, "sha", side_effect=AssertionError("tick hash opened")), \
             self.assertRaisesRegex(ValueError, "structural timestamp outside"):
            self.audit()

    def test_restricted_or_mislabeled_path_denied_before_metadata(self):
        with patch.object(q, "_metadata", side_effect=AssertionError("metadata opened")):
            with self.assertRaisesRegex(ValueError, "outside development"):
                q.qualify_synthetic_month(self.raw,self.ref,self.cal,date(2025,1,1),date(2025,1,31))
            with self.assertRaises(ValueError):
                q.qualify_synthetic_month(self.raw,self.ref,self.cal,date(2017,4,1),date(2017,4,30))

    def test_alias_hardlink_and_root_overlap_denied_before_metadata(self):
        with patch.object(q, "_metadata", side_effect=AssertionError("metadata opened")):
            with self.assertRaisesRegex(ValueError, "separate"):
                q.qualify_synthetic_month(self.raw,self.raw,self.cal,self.first,self.last)
            self.refsource.unlink()
            os.link(self.source,self.refsource)
            with self.assertRaisesRegex(ValueError, "single-link"):
                self.audit()
            self.refsource.unlink()
            self.refsource.symlink_to(self.source)
            with self.assertRaisesRegex(ValueError, "alias"):
                self.audit()

    def test_reference_timezone_and_scale_metadata_not_assumed(self):
        for key,value in (("timezone","Europe/London"),("price_scale",200000),("rows",True)):
            with self.subTest(key=key):
                self.write_ref_manifest(1)
                self.alter(self.rf,lambda m:m.update({key:value}))
                with self.assertRaisesRegex(ValueError, "reference metadata"):
                    self.audit()

    def test_reference_naive_timestamp_or_noncanonical_integer_rejected(self):
        for stamp,bid in (("2017-03-12T07:00:00.000","110001"),
                          (self.utc(self.t),"0110001"),(self.utc(self.t),"110001.0")):
            with self.subTest(stamp=stamp,bid=bid):
                self.refsource.write_text(",".join(q.REFERENCE_HEADER)+f"\n{stamp},{bid},110002,1\n")
                self.write_ref_manifest(1)
                with self.assertRaises(ValueError):
                    self.audit()

    def test_structural_summary_must_match_independently_parsed_stream(self):
        self.alter(self.rm,lambda m:m["validation"].update(ticks=2))
        with self.assertRaisesRegex(ValueError,"structural validation mismatch"):
            self.audit()

    def test_reference_declared_row_count_checked_against_stream(self):
        self.alter(self.rf,lambda m:m.update(rows=2))
        with self.assertRaisesRegex(ValueError,"row count mismatch"):
            self.audit()

    def test_structural_gap_milliseconds_recomputed_exactly(self):
        t2 = self.t+timedelta(minutes=1,milliseconds=7)
        self.write_ticks([(self.t,"1.10001","1.10002","1"),(t2,"1.10001","1.10002","1")],
                         [(self.t,110001,110002,1),(t2,110001,110002,1)])
        self.write_calendar([(self.t,self.t+timedelta(minutes=2))])
        result = self.audit()
        self.assertEqual(result["max_gap_ms"],60007)
        self.assertEqual(result["status"],"synthetic_consistent")
        self.alter(self.rm,lambda m:m["validation"].update(max_gap_ms=60000))
        with self.assertRaisesRegex(ValueError,"structural validation mismatch"):
            self.audit()

    def test_manifest_and_tick_byte_changes_are_detected(self):
        self.refsource.write_bytes(self.refsource.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "artifact hash"):
            self.audit()

    def test_metadata_changed_after_parse_before_fingerprint_rejected(self):
        actual = q._metadata
        def mutate(path):
            value = actual(path)
            if path == self.cm:
                path.write_bytes(path.read_bytes()+b" ")
            return value
        with patch.object(q,"_metadata",side_effect=mutate), \
             self.assertRaisesRegex(ValueError, "artifact hash"):
            self.audit()

    def test_final_rehash_detects_mutation_during_row_comparison(self):
        actual = q._rows
        def mutate(path, **kw):
            yield from actual(path, **kw)
            if kw["reference"]:
                self.cm.write_bytes(self.cm.read_bytes()+b" ")
        with patch.object(q,"_rows",side_effect=mutate), \
             self.assertRaisesRegex(ValueError, "changed during audit"):
            self.audit()

    def test_exact_decimal_scale_independent_of_low_precision(self):
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(q._scaled_decimal("1.10001",5,positive=True),110001)
            with self.assertRaisesRegex(ValueError,"fractional"):
                q._scaled_decimal("1.1000100000000000000000000001",5,positive=True)
            self.assertEqual(self.audit()["status"], "synthetic_consistent")

    def test_fractional_volume_and_overprecision_quote_fail_closed(self):
        for price,vol in (("1.100011","1"),("1.10001","1.1")):
            with self.subTest(price=price,vol=vol):
                self.write_ticks([(self.t,price,"1.10002",vol)], [(self.t,110001,110002,1)])
                with self.assertRaisesRegex(ValueError,"fractional"):
                    self.audit()

    def test_numeric_overflow_or_unbounded_exponent_rejected(self):
        for token in ("1e100000000","1e-100000000","9223372036854775808","NaN","1_000"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                q._scaled_decimal(token,0,positive=True)

    def test_leap_month_last_millisecond_inclusive_and_end_exclusive(self):
        self.first,self.last=date(2020,2,1),date(2020,2,29)
        self.fixture_paths()
        t=datetime(2020,2,29,23,59,59,999000,tzinfo=timezone.utc)
        self.write_ticks([(t,"1.10001","1.10002","1")],[(t,110001,110002,1)])
        self.write_calendar([(t.replace(second=0,microsecond=0),datetime(2020,3,1,tzinfo=timezone.utc))])
        self.assertEqual(self.audit()["status"],"synthetic_consistent")
        self.refsource.write_text(",".join(q.REFERENCE_HEADER)+"\n2020-03-01T00:00:00.000Z,110001,110002,1\n")
        self.write_ref_manifest(1)
        with self.assertRaisesRegex(ValueError,"outside month"):
            self.audit()
