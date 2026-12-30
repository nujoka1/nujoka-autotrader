"""Generated QDM-shaped CSV through disk storage and the signed pullback runner."""
import csv
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

import test_pullback_scan as helpers
from autotrader import candle_store, paper_fixture, pullback_scan as scan, qdm_bulk, warehouse
from autotrader.research_replay import candle_rows, millis
from autotrader.tick_execution import Tick


class DiskPipelineTests(TestCase):
    setUpClass = classmethod(helpers.ScanTests.setUpClass.__func__)
    setUp = helpers.ScanTests.setUp
    directory = helpers.ScanTests.directory
    signed = helpers.ScanTests.signed
    journal = helpers.ScanTests.journal
    args = helpers.ScanTests.args

    def fixture(self, scenario):
        import pyarrow.parquet as pq

        reference = scan.replay("regular", scenario)
        first, last = date(2021, 2, 1), date(2021, 2, 28)
        root = self.directory()
        raw, store, bars = (root / name / "2021/02" for name in ("raw", "warehouse", "candles"))
        raw.mkdir(parents=True)
        source = raw / "ticks.csv"
        with source.open("x", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["DateTime", "Bid", "Ask", "Volume"])
            for event in reference.events:
                if isinstance(event, scan.TimedQuote):
                    stamp = candle_store.EPOCH + timedelta(milliseconds=event.available_ms)
                    writer.writerow([stamp.strftime("%Y%m%d %H:%M:%S.%f")[:-3],
                                     Decimal(event.bid_points)/100000,
                                     Decimal(event.ask_points)/100000, 1])
        receipt = qdm_bulk.validate(source, first, last)
        self.assertEqual(receipt["timezone"], "unconfirmed")
        (raw / "manifest.json").write_text(json.dumps(dict(
            start=str(first), end_inclusive=str(last), validation=receipt)))
        with self.assertRaisesRegex(ValueError, "explicit UTC"):
            warehouse.convert(raw, store, first, last)
        self.assertFalse(store.exists())
        # This fixture authors timestamps directly in UTC. Only the disk reserve
        # is simulated, as in the existing synthetic warehouse integration test.
        with patch.object(warehouse.shutil, "disk_usage") as usage:
            usage.return_value.free = 200 * 1024**3
            self.assertEqual(warehouse.convert(raw, store, first, last, True), "converted")
        self.assertEqual(candle_store.build(store, bars, first, last), "derived_unreconciled")
        meta = json.loads((bars / "manifest.json").read_text())
        self.assertFalse(meta["calendar_reconciled"] or meta["research_accepted"])
        self.assertEqual(meta["ticks"], receipt["ticks"])
        self.assertEqual(len(meta["outputs"]), 21)
        completed = [(e.open_ms, e.open_x2, e.high_x2, e.low_x2, e.close_x2, e.tick_count)
                     for e in reference.events if isinstance(e, scan.CompletedMid)]
        stored = list(candle_rows(bars / "1_mid.csv"))
        self.assertEqual(stored[:-1], completed)
        self.assertEqual(sum(row[-1] for row in stored), receipt["ticks"])
        self.assertGreater(stored[-1][0], completed[-1][0])
        parquet = store / "ticks.parquet"
        binding = dict(synthetic_only=True, source_sha256=receipt["sha256"],
                       parquet_sha256=warehouse.sha(parquet),
                       candles_sha256=warehouse.sha(bars / "manifest.json"),
                       rows=receipt["ticks"], completed=len(completed))

        def disk_partition(ticks, month):
            self.assertEqual(month, first)
            self.assertEqual(warehouse.convert(raw, store, first, last, True), "reused")
            self.assertEqual(candle_store.build(store, bars, first, last), "reused")
            self.assertEqual(warehouse.sha(parquet), binding["parquet_sha256"])
            self.assertEqual(warehouse.sha(bars / "manifest.json"), binding["candles_sha256"])
            with pq.ParquetFile(parquet) as pf:
                rows = tuple(warehouse.iter_parquet_rows(pf, first, last, receipt["ticks"]))
            decoded = tuple(Tick(millis(t), b, a) for t, b, a, _ in rows)
            self.assertEqual(decoded, ticks)
            self.assertTrue(all(v == 1 for _, _, _, v in rows))
            self.assertEqual(tuple(scan._events(decoded)), reference.events)
            return rows, decoded, dict(binding)

        return disk_partition, binding, (source, parquet, bars / "1_mid.csv")

    def test_disk_to_signed_settlement(self):
        for scenario in range(3):
            with self.subTest(scenario=scenario):
                reader, binding, _ = self.fixture(scenario)
                args = self.args(scenario)
                with patch.object(scan, "_partition", reader):
                    result = paper_fixture.run_series(**args)
                self.assertFalse(result["research_accepted"] or result["paper_authorized"]
                                 or result["trading_authorized"] or result["review_required"])
                rows = result["receipts"]
                self.assertEqual([r["reason"] for r in rows],
                                 ["target", "stop", "stop", "loss_consecutive_loss_latch"])
                self.assertEqual(len(self.saved), 4)
                self.assertEqual(len({r["tape_sha256"] for r in rows}), 1)
                balance = Decimal(2500)
                for r in rows:
                    self.assertEqual(r["warehouse"]["partition"], binding)
                    self.assertFalse(r["warehouse"]["timezone_qualified"])
                    self.assertEqual(Decimal(r["equity_usd"]), balance)
                    if r["trade"]:
                        t = r["trade"]
                        gross = Decimal(t["units"]) * t["side"] * (t["exit_points"] - t["entry_points"]) / 100000
                        balance += gross - Decimal(t["commission_usd"]) - Decimal(t["financing_debit_usd"])
                    self.assertEqual(Decimal(r["capital"]["balance_usd"]), balance)
                self.assertIsNone(rows[-1]["evidence"])
                self.assertEqual(args["journal"].snapshot().closed_count, 3)

    def test_tamper_stops_before_first_claim(self):
        for index, message in enumerate(("existing warehouse mismatch", "existing warehouse mismatch",
                                         "existing candle partition mismatch")):
            with self.subTest(index=index):
                reader, _, paths = self.fixture(0)
                args = self.args()
                with paths[index].open("ab") as out:
                    out.write(b"changed")
                with patch.object(scan, "_partition", reader), self.assertRaisesRegex(ValueError, message):
                    paper_fixture.run_series(**args)
                self.assertFalse(self.saved)
                self.assertFalse((args["account_ref"].root / "0.begin").exists())
                self.assertEqual(args["journal"].snapshot().checkpoint.sequence, 1)

    def test_changed_partition_between_opportunities(self):
        reader, _, paths = self.fixture(0)
        args = self.args()
        retain = args["retain_receipt"]

        def change_after_first(*pins):
            self.assertEqual(pins[0], 0)
            self.assertTrue(retain(*pins))
            with paths[1].open("ab") as out:
                out.write(b"changed")
            return True

        args["retain_receipt"] = change_after_first
        with patch.object(scan, "_partition", reader), self.assertRaisesRegex(
                ValueError, "existing warehouse mismatch"):
            paper_fixture.run_series(**args)
        self.assertEqual(len(self.saved), 1)
        self.assertEqual(args["journal"].snapshot().closed_count, 1)
        self.assertTrue((args["account_ref"].root / "0.end").is_file())
        self.assertFalse((args["account_ref"].root / "1.begin").exists())
