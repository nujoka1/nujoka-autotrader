"""Synthetic-only, fail-closed raw/Parquet/candle transformation checks."""
import csv
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader import candle_store as candles, warehouse
from autotrader.qdm_bulk import validate
from autotrader.warehouse_parity import audit_month

START, LAST = date(2017, 3, 1), date(2017, 3, 31)


def write_manifest(directory, manifest):
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def manifest(directory):
    return json.loads((directory / "manifest.json").read_text(encoding="utf-8"))


class ManifestAndAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.w = dict(start=str(START), end_inclusive=str(LAST), timezone="UTC",
                      rows=3, price_scale=100000, source_sha256="a"*64,
                      parquet_sha256="b"*64, calendar_reconciled=False)
        self.c = dict(start=str(START), end_inclusive=str(LAST), ticks=3,
                      source_sha256="b"*64, price_scale=200000,
                      calendar_reconciled=False, research_accepted=False,
                      outputs={f"{n}_{s}.csv":"c"*64 for n in candles.PERIODS for s in candles.SIDES})

    def test_warehouse_manifest_rejects_wrong_units_counts_and_certification(self):
        warehouse.validate_warehouse_manifest(self.w, START, LAST)
        for mutation in (dict(price_scale=200000),dict(price_scale=100000.0),
                         dict(rows=True),dict(rows=0),dict(timezone="Europe/London"),
                         dict(calendar_reconciled=True),dict(source_sha256="bad")):
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                warehouse.validate_warehouse_manifest(self.w | mutation, START, LAST)

    def test_candle_manifest_rejects_wrong_units_counts_output_set_and_certification(self):
        candles.validate_candle_manifest(self.c, self.w, START, LAST)
        for mutation in (dict(price_scale=100000),dict(ticks=True),dict(ticks=4),
                         dict(outputs={"15_mid.csv":"c"*64}),
                         dict(source_sha256="d"*64), dict(research_accepted=True)):
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                candles.validate_candle_manifest(self.c | mutation, self.w, START, LAST)

    def test_boundary_and_duplicate_roots_rejected_before_payload_access(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"2017"/"03"
            restricted=Path(temp)/"restricted"/"2025"/"01"
            with patch("autotrader.warehouse_parity._metadata") as read:
                with self.assertRaises(ValueError):
                    audit_month(p,p,p,START,LAST)
                with self.assertRaises(ValueError):
                    audit_month(restricted,restricted,restricted,date(2025,1,1),date(2025,1,31))
                read.assert_not_called()


class WarehouseParityIntegrationTests(unittest.TestCase):
    def setUp(self):
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            if os.environ.get("REQUIRE_WAREHOUSE") == "1":
                self.fail("required warehouse integration dependency unavailable")
            self.skipTest("optional PyArrow unavailable")
        self.pa, self.pq = pa, pq
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.raw,self.w,self.c=[root/k/"2017"/"03" for k in ("raw","parquet","candles")]
        self.raw.mkdir(parents=True)
        source=self.raw/"ticks.csv"
        source.write_text(
            "DateTime,Bid,Ask,Volume\n"
            "20170301 00:14:59.999,1.00000,1.00001,5\n"
            "20170301 00:15:00.000,1.00004,1.00005,7\n"
            "20170301 00:15:00.000,1.00002,1.00009,0\n"
            "20170301 00:45:00.000,1.00001,1.00002,2\n",
            encoding="utf-8")
        write_manifest(self.raw,dict(start=str(START),end_inclusive=str(LAST),
                                     validation=validate(source,START,LAST)))
        with patch("autotrader.warehouse.shutil.disk_usage",
                   return_value=type("Usage",(),{"free":200*1024**3})()):
            self.assertEqual(warehouse.convert(self.raw,self.w,START,LAST,True),"converted")
        self.assertEqual(candles.build(self.w,self.c,START,LAST),"derived_unreconciled")

    def audit(self):
        return audit_month(self.raw,self.w,self.c,START,LAST)

    def rewrite_parquet(self, table):
        path=self.w/"ticks.parquet"
        self.pq.write_table(table,path)
        wm=manifest(self.w)
        wm["parquet_sha256"]=warehouse.sha(path)
        write_manifest(self.w,wm)
        cm=manifest(self.c)
        cm["source_sha256"]=wm["parquet_sha256"]
        write_manifest(self.c,cm)

    def test_full_row_parity_and_reuse_are_read_only_and_nonqualifying(self):
        result=self.audit()
        self.assertEqual(result["ticks"],4)
        self.assertEqual(len(result["candle_rows"]),21)
        self.assertEqual(result["candle_rows"]["15_mid.csv"],3)
        self.assertTrue(result["raw_parquet_row_parity"])
        self.assertTrue(result["candle_row_parity"])
        for flag in ("source_clock_independently_verified","calendar_reconciled",
                     "research_accepted","trading_authorized"):
            self.assertIs(result[flag],False)
        self.assertEqual(warehouse.convert(self.raw,self.w,START,LAST,True),"reused")
        self.assertEqual(candles.build(self.w,self.c,START,LAST),"reused")
        self.assertEqual(self.audit(),result)

    def test_candle_corruption_with_rewritten_hash_fails_row_parity(self):
        path=self.c/"15_mid.csv"
        with path.open(newline="") as f:
            rows=list(csv.reader(f))
        rows[1][1]=str(int(rows[1][1])+2)
        with path.open("w",newline="") as f:
            csv.writer(f).writerows(rows)
        cm=manifest(self.c)
        cm["outputs"][path.name]=warehouse.sha(path)
        write_manifest(self.c,cm)
        with self.assertRaisesRegex(ValueError,"candle row parity mismatch"):
            self.audit()

    def test_warehouse_corruption_with_rewritten_hashes_fails_raw_parity(self):
        table=self.pq.ParquetFile(self.w/"ticks.parquet").read()
        column=table.schema.get_field_index("source_volume")
        self.rewrite_parquet(table.set_column(column,"source_volume",
                            self.pa.array([6,7,0,2],type=self.pa.int64())))
        with self.assertRaisesRegex(ValueError,"raw/Parquet row parity mismatch"):
            self.audit()

    def test_wrong_timestamp_precision_rejected_despite_rewritten_hashes(self):
        table=self.pq.ParquetFile(self.w/"ticks.parquet").read()
        column=table.schema.get_field_index("timestamp")
        self.rewrite_parquet(table.set_column(column,"timestamp",
                            table.column(column).cast(self.pa.timestamp("us",tz="UTC"))))
        with self.assertRaisesRegex(ValueError,"schema or row count mismatch"):
            self.audit()
        with self.assertRaisesRegex(ValueError,"schema or row count mismatch"):
            candles.build(self.w,self.c,START,LAST)

    def test_reuse_rejects_bad_scale(self):
        wm=manifest(self.w)
        wm["price_scale"]=200000
        write_manifest(self.w,wm)
        with self.assertRaisesRegex(ValueError,"scale/timezone/count"):
            warehouse.convert(self.raw,self.w,START,LAST,True)
        with self.assertRaisesRegex(ValueError,"scale/timezone/count"):
            candles.build(self.w,self.c,START,LAST)
