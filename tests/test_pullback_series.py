"""No historical data or broker. Test signatures are supplied by the fixture harness."""
from dataclasses import replace
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

import test_pullback_warehouse as helpers
from autotrader import fxpro_continuous as capital, paper_fixture as runner, pullback_series as series
from autotrader.momentum_pullback import MINUTE_MS, START_MS
from autotrader.paper_release_policy import identity
from autotrader.risk_receipt import _encode
from autotrader.tick_execution import Tick


class SeriesClockTests(TestCase):
    def test_same_time_multiplicity_without_second_quote(self):
        first = Tick(START_MS, 100, 103)
        events, gaps, repeats = series._clock([first, first, replace(
            first, ms=START_MS + MINUTE_MS)], START_MS)
        self.assertEqual((len(events), gaps, repeats), (3, [], 1))
        self.assertEqual(events[-1].tick_count, 2)
        self.assertEqual(events[-1].close_x2, 203)

    def test_ambiguous_or_reversed_ticks_and_active_gap_fail(self):
        t = Tick(START_MS, 100, 103)
        for other in (replace(t, ask=104), replace(t, ms=t.ms-1),
                      replace(t, ms=t.ms+2*MINUTE_MS)):
            with self.assertRaises(ValueError):
                series._clock((t, other), t.ms)

    def test_pre_window_gap_retains_only_new_context(self):
        t = Tick(START_MS, 100, 103)
        later = replace(t, ms=t.ms + 3*MINUTE_MS)
        events, gaps, _ = series._clock([t, later], later.ms)
        self.assertEqual(len(events), 1)
        self.assertEqual(gaps, [[START_MS+MINUTE_MS, later.ms]])
        self.assertEqual(events[0].available_ms, later.ms)


class SeriesTests(TestCase):
    setUpClass = classmethod(helpers.WarehouseTests.setUpClass.__func__)
    signed = helpers.WarehouseTests.signed
    directory = helpers.WarehouseTests.directory
    journal = helpers.WarehouseTests.journal
    setUp = helpers.WarehouseTests.setUp

    def args(self, scenario=0):
        journal = self.journal(0, scenario)
        ref = capital.initialize(self.directory(), scenario=scenario, journal=journal,
                                 warehouse_fixture=True, series=True)
        self.saved = []
        return dict(roots=tuple(self.directory() for _ in series.SCHEDULE),
                    scenario=scenario, journal=journal, account_ref=ref,
                    trust=_encode(self.trust), expected_trust_sha256=identity(self.trust),
                    review_plan=lambda p: _encode(self.signed(p)),
                    retain_receipt=lambda *pins: self.saved.append(pins) is None)

    def test_three_paths_across_months(self):
        for scenario in range(3):
            with self.subTest(scenario=scenario):
                args = self.args(scenario)
                report = runner.run_series(**args)
                self.assertFalse(report["review_required"] or report["research_accepted"]
                                 or report["trading_authorized"] or report["paper_authorized"])
                rows = report["receipts"]
                self.assertEqual([r["reason"] for r in rows],
                                 ["target", "stop", "stop", "loss_consecutive_loss_latch"])
                self.assertEqual([r["checkpoint"]["sequence"] for r in rows], [3, 5, 7, 7])
                self.assertEqual(len(self.saved), 4)
                cross = rows[1]["warehouse"]
                self.assertEqual([p["month"] for p in cross["partitions"]], ["2021-01", "2021-02"])
                self.assertEqual(len(cross["missing_intervals"]), 2)
                self.assertEqual(cross["duplicate_prints"], 1)
                self.assertIsNone(rows[-1]["evidence"])
                balance = Decimal(2500)
                head = args["account_ref"].checkpoint
                for i, r in enumerate(rows):
                    self.assertEqual(r["capital_previous"], head)
                    self.assertEqual(Decimal(r["equity_usd"]), balance)
                    if r["trade"]:
                        balance += Decimal(r["trade"]["net_usd"])
                    self.assertEqual(Decimal(r["capital"]["balance_usd"]), balance)
                    head = r["capital_checkpoint"]
                    self.assertEqual(self.saved[i], (i, r["plan_sha256"], identity(r), head))
                self.assertEqual(args["journal"].snapshot().closed_count, 3)
                with self.assertRaises(ValueError):
                    runner.run_series(**args)

    def test_missing_checkpoint_ack_stops_without_retry(self):
        args = self.args()
        args["retain_receipt"] = lambda *_: False
        with self.assertRaisesRegex(ValueError, "unacknowledged"):
            runner.run_series(**args)
        self.assertEqual(args["journal"].snapshot().closed_count, 1)
        self.assertFalse((args["roots"][1] / "plan.json").exists())
        with self.assertRaises(ValueError):
            runner.run_series(**args)

    def test_no_source_substitution_or_repeated_root(self):
        args = self.args()
        with self.assertRaises(ValueError):
            runner.run_series(**(args | dict(roots=(args["roots"][0],)*4)))
        ref = replace(args["account_ref"], series=False)
        with self.assertRaises(ValueError):
            runner.provision(args["roots"][0], journal=args["journal"], scene=0, scenario=0,
                             equity=2500, trust_sha256=identity(self.trust),
                             account_ref=ref, warehouse_fixture=True)
        self.assertEqual(args["journal"].snapshot().checkpoint.sequence, 1)

    def test_changed_second_partition_fails_before_second_claim(self):
        args = self.args()
        original = series._roundtrip

        def corrupt(ticks, first, last):
            rows, digest, version = original(ticks, first, last)
            if first.month == 2:
                rows = rows[:-1]
            return rows, digest, version

        with patch.object(series, "_roundtrip", corrupt), self.assertRaises(ValueError):
            runner.run_series(**args)
        self.assertEqual(len(self.saved), 1)
        self.assertEqual(args["journal"].snapshot().closed_count, 1)
        self.assertFalse((args["account_ref"].root / "1.begin").exists())
