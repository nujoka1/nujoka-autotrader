"""Generated warehouse ticks only. No user data paths or external services."""
from dataclasses import replace
import importlib.util
import os
from unittest import TestCase
from unittest.mock import patch

import test_fxpro_continuous as helpers
from autotrader import fxpro_continuous as capital, paper_fixture as runner
from autotrader import pullback_warehouse as replay
from autotrader.market_conditions import TimedQuote
from autotrader.momentum_pullback import CompletedMid, MINUTE_MS, START_MS, END_MS
from autotrader.paper_release_policy import identity
from autotrader.pullback_loss_journal import LossJournal
from autotrader.pullback_news import NewsGatedPullbackExecutionCase
from autotrader.pullback_research_protocol import KEY, PRIMARY, SCENARIOS, SCENES
from autotrader.pullback_research_tapes import generate
from autotrader.risk_receipt import _encode
from autotrader.tick_execution import Tick


class ClockTests(TestCase):
    def test_half_open_minute_and_no_final_flush(self):
        t = START_MS
        data = [Tick(t, 101, 104), Tick(t+59999, 100, 101), Tick(t+60000, 200, 203)]
        events = list(replay._events(data))
        self.assertEqual(events[-2], TimedQuote(t+60000, t+60000, t+60000, 200, 203))
        self.assertEqual(events[-1], CompletedMid(t, t+60000, 1, 205, 205, 201, 201, 2))
        self.assertEqual(len(events), 4)
        self.assertEqual(len(list(replay._events(data[:2]))), 2)
        late = data[:2] + [Tick(t+60037, 90, 91)]
        self.assertEqual(list(replay._events(late))[-1], replace(events[-1], available_ms=t+60037))

    def test_clock_and_gap_fail_closed(self):
        for stamps in ((START_MS-1,), (END_MS,), (START_MS, START_MS),
                       (START_MS+1, START_MS), (START_MS, START_MS+2*MINUTE_MS)):
            with self.subTest(stamps=stamps), self.assertRaises(ValueError):
                list(replay._events(Tick(ms, 100, 101) for ms in stamps))

    def test_registered_indices_only_before_warehouse(self):
        with patch.object(replay, "_roundtrip", side_effect=AssertionError("unexpected read")):
            for pair in ((True, 0), (0, False), ("2025-01", 0), (-1, 0), (0, 3), (10, 0)):
                with self.assertRaises(ValueError):
                    replay.generate_replay(*pair)


class WarehouseTests(TestCase):
    setUpClass = classmethod(helpers.ContinuousTests.setUpClass.__func__)
    signed = helpers.ContinuousTests.signed
    directory = helpers.ContinuousTests.directory
    recover = helpers.ContinuousTests.recover

    def setUp(self):
        if importlib.util.find_spec("pyarrow") is None:
            if os.environ.get("REQUIRE_WAREHOUSE") == "1":
                self.fail("required PyArrow unavailable")
            self.skipTest("optional PyArrow unavailable")

    def journal(self, scene, scenario):
        cfg = SCENARIOS[scenario]
        tape = generate(SCENES[scene], cfg)
        policy = NewsGatedPullbackExecutionCase(
            PRIMARY, cfg.costs, cfg.timing, tape.timeline).report().policy_sha256
        journal = LossJournal(self.directory() / "pullback-loss-fixture", journal_id="warehouse",
                              scope_sha256=policy, mode="two_loss_latch", reset_key=KEY,
                              now_ms=tape.events[0].open_ms)
        self.addCleanup(journal.close)
        return journal

    def prepare(self, scene, scenario, *, warehouse=True, equity=10000, ref=None, journal=None):
        root = self.directory()
        if journal is None:
            journal = self.journal(scene, scenario)
        plan = runner.provision(root, journal=journal, scene=scene, scenario=scenario,
                                equity=equity, trust_sha256=identity(self.trust),
                                account_ref=ref, warehouse_fixture=warehouse)
        return dict(root=root, journal=journal, envelope=_encode(self.signed(plan)),
                    expected_plan_sha256=identity(plan), trust=_encode(self.trust),
                    expected_trust_sha256=identity(self.trust), account_ref=ref)

    def test_signed_isolated_decision_parity(self):
        self.assertEqual((len(SCENES), len(SCENARIOS)), (10, 3))
        for i in range(len(SCENARIOS)):
            for scene in range(len(SCENES)):
                with self.subTest(scene=scene, scenario=i):
                    original = runner.run(**self.prepare(scene, i, warehouse=False))
                    args = self.prepare(scene, i)
                    result = runner.run(**args)
                    for field in ("status", "reason", "review", "trade"):
                        self.assertEqual(result[field], original[field])
                    self.assertEqual(result["strategy"], "eurusd_momentum_pullback_primary")
                    self.assertTrue(result["warehouse"]["synthetic_only"])
                    self.assertFalse(result["trading_authorized"] or result["paper_authorized"]
                                     or result["retry_authorized"] or result["warehouse"]["research_accepted"])
                    self.assertEqual(result["order_state"], "no_order_created")
                    self.assertEqual(self.recover(args, result, None), "acknowledged")

    def test_continuous_book_and_loss_latch(self):
        journal = self.journal(0, 2)
        ref = capital.initialize(self.directory(), scenario=2, journal=journal, warehouse_fixture=True)
        with self.assertRaises(ValueError):
            self.prepare(0, 2, warehouse=False, equity=2500, ref=ref, journal=journal)
        with self.assertRaises(ValueError):
            self.prepare(0, 2, warehouse=False, equity=2500,
                         ref=replace(ref, warehouse_fixture=False), journal=journal)
        for scene in range(3):
            args = self.prepare(scene, 2, equity=2500, ref=ref, journal=journal)
            result = runner.run(**args)
            self.assertEqual(result["reason"], "stop" if scene < 2 else "loss_consecutive_loss_latch")
            self.assertEqual(result["loss_latched"], scene >= 1)
            self.assertEqual(self.recover(args, result, ref), "acknowledged")
            ref = replace(ref, checkpoint=result["capital_checkpoint"])
        self.assertEqual(result["capital"]["balance_usd"], "2497.1859993")
        self.assertIsNone(result["evidence"])
        self.assertEqual(journal.snapshot().closed_count, 2)

    def test_small_capital_still_rejected(self):
        r = runner.run(**self.prepare(0, 0, equity=100))
        self.assertEqual(r["reason"], "minimum_exceeds_budget")
        self.assertIsNone(r["trade"])
        self.assertIsNone(r["evidence"])

    def test_changed_rows_and_candles_rejected_before_claim(self):
        args = self.prepare(0, 0)
        original = replay._roundtrip

        def changed(*params):
            rows, digest, version = original(*params)
            t, b, a, v = rows[-1]
            return rows[:-1] + ((t, b-1, a, v),), digest, version

        for target, effect in (("_roundtrip", changed), ("derive_fast", lambda rows, emit: (0, set()))):
            with patch.object(replay, target, effect), self.assertRaises(ValueError):
                runner.run(**args)
        self.assertFalse((args["root"] / "attempt").exists())
        self.assertEqual(args["journal"].snapshot().checkpoint.sequence, 1)

    def test_changed_tape_after_signing_rejected(self):
        args = self.prepare(0, 0)
        tape = replay.generate_replay(0, 0)
        for changed in (replace(tape, events=tape.events[:-1]),
                        replace(tape, timeline=replay.CalendarTimeline((), ())),
                        replace(tape, evidence=dict(tape.evidence, parquet_sha256="0"*64))):
            with patch.object(replay, "generate_replay", return_value=changed):
                with self.assertRaises(ValueError):
                    runner.run(**args)
        self.assertFalse((args["root"] / "attempt").exists())
