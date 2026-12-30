"""No historical data or broker. Test signatures are supplied by the fixture harness."""
from dataclasses import replace
from decimal import Decimal
from unittest import TestCase

import test_pullback_warehouse as helpers
from autotrader import fxpro_continuous as capital, paper_fixture as runner, pullback_series as series
from autotrader.paper_release_policy import identity
from autotrader.risk_receipt import _encode


class ScanTests(TestCase):
    setUpClass = classmethod(helpers.WarehouseTests.setUpClass.__func__)
    signed = helpers.WarehouseTests.signed
    directory = helpers.WarehouseTests.directory
    journal = helpers.WarehouseTests.journal
    setUp = helpers.WarehouseTests.setUp

    def args(self, scenario=0, mode="regular"):
        journal = self.journal(0, scenario)
        ref = capital.initialize(self.directory(), scenario=scenario, journal=journal,
                                 warehouse_fixture=True, series=True, scan=mode)
        self.saved = []
        return dict(roots=tuple(self.directory() for _ in series.SCHEDULE),
                    scenario=scenario, journal=journal, account_ref=ref,
                    trust=_encode(self.trust), expected_trust_sha256=identity(self.trust),
                    review_plan=lambda p: _encode(self.signed(p)),
                    retain_receipt=lambda *pins: self.saved.append(pins) is None)

    def test_intraday_risk_and_cursor_chain(self):
        for scenario in range(3):
            with self.subTest(scenario=scenario):
                args = self.args(scenario)
                result = runner.run_series(**args)
                rows = result["receipts"]
                self.assertFalse(result["review_required"] or result["paper_authorized"]
                                 or result["trading_authorized"] or result["research_accepted"])
                self.assertEqual([r["reason"] for r in rows],
                                 ["target", "stop", "stop", "loss_consecutive_loss_latch"])
                self.assertEqual([r["checkpoint"]["sequence"] for r in rows], [3, 5, 7, 7])
                self.assertEqual(len({r["tape_sha256"] for r in rows}), 1)
                self.assertIsNone(rows[-1]["trade"])
                self.assertIsNone(rows[-1]["evidence"])
                self.assertTrue(rows[-1]["loss_latched"])
                cursor, balance, last = 0, Decimal(2500), 0
                head = args["account_ref"].checkpoint
                for r in rows:
                    scan = r["scan"]
                    self.assertEqual(scan["start"], cursor)
                    self.assertGreater(scan["end"], cursor)
                    cursor = scan["end"]
                    self.assertIsNone(scan["gap"])
                    self.assertEqual(scan["day_start_usd"], "2500")
                    self.assertEqual(r["capital_previous"], head)
                    head = r["capital_checkpoint"]
                    self.assertEqual(Decimal(r["equity_usd"]), balance)
                    if r["trade"]:
                        trade = r["trade"]
                        self.assertGreater(trade["entry_ms"], last)
                        last = trade["exit_ms"]
                        self.assertEqual(last // 86400000, rows[0]["trade"]["entry_ms"] // 86400000)
                        balance += Decimal(trade["net_usd"])
                    self.assertEqual(Decimal(r["capital"]["balance_usd"]), balance)
                self.assertEqual(len(self.saved), 4)
                with self.assertRaises(ValueError):
                    runner.run_series(**args)

    def test_gap_waits_for_observed_price_then_halts(self):
        args = self.args(mode="gap")
        result = runner.run_series(**args)
        self.assertTrue(result["review_required"])
        self.assertEqual(len(self.saved), 3)
        row = result["receipts"][-1]
        gap = row["scan"]["gap"]
        self.assertLess(gap["last_ms"], gap["requested_ms"])
        self.assertLess(gap["requested_ms"], gap["resumed_ms"])
        self.assertEqual(row["trade"]["exit_ms"], gap["resumed_ms"])
        self.assertEqual(args["journal"].snapshot().closed_count, 3)
        self.assertFalse((args["account_ref"].root / "3.begin").exists())

    def test_silence_preserves_unsettled_reservation(self):
        args = self.args(mode="silence")
        with self.assertRaisesRegex(ValueError, "unresolved generated case"):
            runner.run_series(**args)
        self.assertEqual(len(self.saved), 2)
        loss = args["journal"].snapshot()
        self.assertEqual(loss.closed_count, 2)
        self.assertIsNotNone(loss.active_case_id)
        root = args["account_ref"].root
        self.assertTrue((root / "2.begin").is_file())
        self.assertFalse((root / "2.end").exists())
        args["roots"] = tuple(self.directory() for _ in series.SCHEDULE)
        with self.assertRaises(ValueError):
            runner.run_series(**args)
        self.assertEqual(args["journal"].snapshot(), loss)

    def test_profile_swap_and_daily_equity(self):
        args = self.args()
        args["account_ref"] = replace(args["account_ref"], scan="gap")
        with self.assertRaisesRegex(ValueError, "wrong account genesis"):
            runner.run_series(**args)
        self.assertFalse(self.saved)
        a = capital.account(1612258320800, dict(balance_usd="2470", peak_usd="2510",
                                                day_start_usd="2500"))
        self.assertEqual((a.equity, a.day_start_equity, a.peak_equity), (2470, 2500, 2510))
