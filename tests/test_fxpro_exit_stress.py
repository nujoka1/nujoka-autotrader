"""Pre-entry exit stress and independent post-close attribution on generated quotes."""
from dataclasses import asdict, replace
from decimal import Decimal as D
from unittest import TestCase
from unittest.mock import patch

import test_fxpro_continuous as helpers
from autotrader import fxpro_continuous as capital, fxpro_exit_stress as stress
from autotrader import paper_fixture as runner
from autotrader.paper_release_policy import identity
from autotrader.pullback_research_protocol import SCENARIOS, SCENES
from autotrader.pullback_research_tapes import generate


class ExitStressTests(TestCase):
    setUpClass = classmethod(helpers.ContinuousTests.setUpClass.__func__)
    directory = helpers.ContinuousTests.directory
    start = helpers.ContinuousTests.start
    prepare = helpers.ContinuousTests.prepare
    signed = helpers.ContinuousTests.signed
    recover = helpers.ContinuousTests.recover

    def test_shocks_do_not_shrink_or_count_original_gap_twice(self):
        cfg = SCENARIOS[0]
        for ms, points in ((0, 5), (1, 5), (100, 5), (101, 10), (400, 20)):
            signed = stress.allowance(replace(cfg.costs, stop_gap_points=150),
                                      replace(cfg.timing, exit_latency_ms=ms))
            self.assertEqual(signed, stress.Allowance(150, points, ms))
        with self.assertRaises(ValueError):
            stress.allowance(cfg.costs, None)

    def test_price_improvement_is_signed(self):
        for side in (-1, 1):
            got = stress.observed_stop(side, 1000, 1000-side*80, 1000-side*60,
                                       1000-side*63, 100, 3)
            self.assertEqual(got["latency_move_points"], -20)
            self.assertEqual(got["beyond_stop_points"], 63)
        with self.assertRaises(ValueError):
            stress.observed_stop(1, 1000, 920, 940, 930, 100, 3)

    def test_all_six_stops_reconcile_without_repricing(self):
        for i, (gap, move, slip, ms, before, after) in enumerate((
                (81, 0, 3, 100, "0.96", "1.81"), (83, 0, 6, 100, "1.57", "2.22"),
                (81, 6, 3, 400, "1", "2"))):
            ref, journal = self.start(i)
            for scene in (0, 1):
                with self.subTest(scenario=i, scene=scene):
                    args = self.prepare(ref, journal, scene, i)
                    r = runner.run(**args)
                    t, e = r["trade"], r["exit_stress"]
                    self.assertEqual(t["side"], 1 if scene == 0 else -1)
                    self.assertEqual(t["stressed_loss_usd"], before)
                    self.assertEqual(t["loss_exceeds_stress_estimate"], i != 1)
                    self.assertEqual(e["entry"], e["final"])
                    self.assertTrue(e["final"]["allowed"])
                    self.assertEqual(e["final"]["stressed_loss_usd"], after)
                    self.assertLess(-D(t["net_usd"]), D(after))
                    self.assertEqual(e["stop"], dict(gap_points=gap, latency_move_points=move,
                                    exit_slippage_points=slip, elapsed_ms=ms,
                                    beyond_stop_points=gap + move + slip))
                    self.assertEqual(t["side"] * (t["stop_points"] - t["exit_points"]),
                                     gap + move + slip)
                    self.assertFalse(e["loss_exceeded"] or e["review_required"])
                    self.assertEqual(self.recover(args, r, ref), "acknowledged")
                    ref = replace(ref, checkpoint=r["capital_checkpoint"])

    def test_insufficient_drawdown_room_blocks_before_probe(self):
        ref, journal = self.start()
        args = self.prepare(ref, journal)
        account = capital.account

        def near_floor(now, binding):
            # Remaining drawdown room is 1.50, between the two estimates.
            return replace(account(now, binding), peak_equity=D("2630"))

        with patch.object(capital, "account", near_floor), patch.object(
                runner.SupervisorChannel, "launch", side_effect=AssertionError("probe")):
            r = runner.run(**args)
        self.assertEqual(r["reason"], "exit_stress_minimum_exceeds_budget")
        self.assertFalse(r["exit_stress"]["entry"]["allowed"])
        self.assertIsNone(r["exit_stress"]["final"])
        self.assertIsNone(r["trade"])
        self.assertEqual(journal.snapshot().checkpoint.sequence, 1)
        self.assertEqual(r["capital"]["balance_usd"], "2500")

    def test_changed_final_check_cannot_reserve(self):
        ref, journal = self.start()
        args = self.prepare(ref, journal)
        original = stress.check
        checks = []

        def changed(*params):
            checks.append(original(*params))
            return checks[0] if len(checks) == 1 else stress.Review(False, "denied", None)

        with patch.object(stress, "check", changed):
            r = runner.run(**args)
        self.assertEqual(len(checks), 2)
        self.assertEqual(r["reason"], "exit_stress_changed")
        self.assertTrue(r["exit_stress"]["entry"]["allowed"])
        self.assertFalse(r["exit_stress"]["final"]["allowed"])
        self.assertEqual(journal.snapshot().checkpoint.sequence, 1)
        self.assertIsNone(r["trade"])

    def test_plan_assumptions_cannot_change(self):
        ref, journal = self.start()
        args = self.prepare(ref, journal)
        with patch.object(stress, "allowance", return_value=stress.Allowance(20, 0, 100)):
            with self.assertRaises(ValueError):
                runner.run(**args)
        self.assertFalse((ref.root / "0.begin").exists())

    def test_unseen_exit_shocks_settle_then_block_next_scene(self):
        # Perturb only quotes after entry. Neither the budget nor size may adapt.
        original = generate(SCENES[0], SCENARIOS[0])
        for gap, drift, exceeds in ((25, 0, False), (0, 10, False), (120, 0, True),
                                    (0, 0, False)):
            with self.subTest(gap=gap, drift=drift):
                ref, journal = self.start()
                events = list(original.events)
                for i in range(-8, 0):
                    q = events[i]
                    jump = gap + (drift if i > -8 else 0)
                    events[i] = replace(q, bid_points=q.bid_points-jump, ask_points=q.ask_points-jump)
                if gap == drift == 0:
                    del events[-7]  # silence at the first eligible fill time
                tape = replace(original, events=tuple(events),
                               sha256=identity([original.sha256, [asdict(q) for q in events[-8:]]]))
                with patch.object(runner, "generate", return_value=tape):
                    args = self.prepare(ref, journal)
                    r = runner.run(**args)
                e = r["exit_stress"]
                self.assertEqual(e["entry"]["stressed_loss_usd"], "1.81")
                self.assertEqual(r["trade"]["units"], "1000")
                self.assertEqual(e["stop"]["gap_points"], 81 + gap)
                self.assertEqual(e["stop"]["latency_move_points"], drift)
                self.assertEqual(e["stop"]["elapsed_ms"], 200 if gap == drift == 0 else 100)
                self.assertEqual(e["loss_exceeded"], exceeds)
                self.assertTrue(e["review_required"])
                self.assertEqual(journal.snapshot().closed_count, 1)
                self.assertIsNone(journal.snapshot().active_case_id)
                self.assertEqual(self.recover(args, r, ref), "acknowledged")
                with self.assertRaisesRegex(ValueError, "breach requires review"):
                    self.prepare(replace(ref, checkpoint=r["capital_checkpoint"]), journal, 1)
