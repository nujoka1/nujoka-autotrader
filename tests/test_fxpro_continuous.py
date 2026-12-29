"""Signed generated paths with real local supervisor children and temporary ledgers."""
from dataclasses import asdict, replace
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import test_paper_fixture as helpers
from autotrader import fxpro_continuous as capital, fxpro_virtual as fx, paper_fixture as runner
from autotrader.paper_release_policy import identity
from autotrader.pullback_loss_journal import LossJournal
from autotrader.pullback_news import NewsGatedPullbackExecutionCase
from autotrader.pullback_research_protocol import KEY, PRIMARY, SCENARIOS, SCENES
from autotrader.pullback_research_tapes import generate
from autotrader.risk_receipt import _encode


class ContinuousTests(TestCase):
    setUpClass = classmethod(helpers.GeneratedFixtureTests.setUpClass.__func__)
    signed = helpers.GeneratedFixtureTests.signed

    def directory(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def start(self, scenario=0):
        cfg = SCENARIOS[scenario]
        tape = generate(SCENES[0], cfg)
        policy = NewsGatedPullbackExecutionCase(
            PRIMARY, cfg.costs, cfg.timing, tape.timeline).report().policy_sha256
        journal = LossJournal(self.directory() / "pullback-loss-fixture",
                              journal_id="continuous-fixture", scope_sha256=policy,
                              mode="two_loss_latch", reset_key=KEY,
                              now_ms=tape.events[0].available_ms)
        self.addCleanup(journal.close)
        return capital.initialize(self.directory(), scenario=scenario, journal=journal), journal

    def prepare(self, ref, journal, scene=0, scenario=0, equity=2500):
        root = self.directory()
        plan = runner.provision(root, journal=journal, scene=scene, scenario=scenario,
                                equity=equity, trust_sha256=identity(self.trust), account_ref=ref)
        return dict(root=root, journal=journal, envelope=_encode(self.signed(plan)),
                    expected_plan_sha256=identity(plan), trust=_encode(self.trust),
                    expected_trust_sha256=identity(self.trust), account_ref=ref)

    def recover(self, args, receipt, ref):
        return runner.recover(args["root"], expected_plan_sha256=args["expected_plan_sha256"],
                              expected_receipt_sha256=identity(receipt), account_ref=ref)["status"]

    def test_all_paths(self):
        self.assertEqual((len(SCENARIOS), len(SCENES)), (3, 10))
        for scenario in range(3):
            ref, journal = self.start(scenario)
            balance = F(2500)
            for scene in range(10):
                with self.subTest(scenario=scenario, scene=scene):
                    args = self.prepare(ref, journal, scene, scenario)
                    receipt = runner.run(**args)
                    self.assertEqual(F(receipt["equity_usd"]), balance)
                    self.assertEqual(receipt["capital_previous"], ref.checkpoint)
                    self.assertEqual(receipt["loss_sha256"], identity(asdict(journal.snapshot())))
                    self.assertFalse(receipt["trading_authorized"] or receipt["paper_authorized"]
                                     or receipt["retry_authorized"])
                    self.assertEqual(receipt["order_state"], "no_order_created")
                    if scene < 2:
                        self.assertEqual(receipt["status"], "closed")
                        self.assertTrue(receipt["evidence"]["probe"]["healthy"])
                        t = receipt["trade"]
                        self.assertEqual(t["units"], "1000")
                        self.assertEqual(t["side"], 1 if scene == 0 else -1)
                        fee = F(70 * 1000 * t["entry_points"], 100000 * 1000000)
                        gross = F(t["side"] * (t["exit_points"] - t["entry_points"]), 100)
                        self.assertEqual(F(t["commission_usd"]), fee)
                        self.assertEqual(F(t["financing_debit_usd"]), 0)
                        self.assertEqual(F(t["net_usd"]), gross - fee)
                        self.assertLess(gross - fee, 0)
                        self.assertEqual(t["exit_reason"], "stop")
                        self.assertEqual(t["loss_exceeds_stress_estimate"], scenario != 1)
                        self.assertEqual(fee - gross > F(t["stressed_loss_usd"]), scenario != 1)
                        balance += gross - fee
                    else:
                        self.assertEqual(receipt["reason"], "loss_consecutive_loss_latch")
                        self.assertIsNone(receipt["trade"])
                        self.assertIsNone(receipt["evidence"])
                    self.assertEqual(receipt["checkpoint"]["sequence"], min(5, 3 + 2 * scene))
                    self.assertEqual(receipt["loss_latched"], scene >= 1)
                    self.assertEqual(receipt["consecutive_losses"], min(2, scene+1))
                    state = receipt["capital"]
                    self.assertEqual(F(state["balance_usd"]), balance)
                    self.assertEqual(F(state["peak_usd"]), 2500)
                    self.assertEqual(F(state["max_drawdown_usd"]), 2500 - balance)
                    self.assertEqual(self.recover(args, receipt, ref), "acknowledged")
                    ref = replace(ref, checkpoint=receipt["capital_checkpoint"])

    def test_rejected_probe_preserves_capital_and_journal(self):
        ref, journal = self.start()
        args = self.prepare(ref, journal)
        before = journal.snapshot()
        with patch.object(runner.SupervisorChannel, "check",
                          return_value=helpers.ProbeResult(False, False, "offline")):
            receipt = runner.run(**args)
        self.assertEqual(receipt["reason"], "rejected_by_supervisor")
        self.assertEqual(receipt["capital"]["balance_usd"], "2500")
        self.assertEqual(journal.snapshot(), before)
        self.assertEqual(self.recover(args, receipt, ref), "acknowledged")
        other = replace(ref, checkpoint=receipt["capital_checkpoint"])
        next_receipt = runner.run(**self.prepare(other, journal, 1))
        self.assertEqual(next_receipt["consecutive_losses"], 1)
        self.assertFalse(next_receipt["loss_latched"])

    def test_pin_and_storage_are_mandatory(self):
        ref, journal = self.start()
        _, other = self.start()
        self.assertEqual(journal.snapshot(), other.snapshot())
        for binding, source, scene, scenario in (
                (None, journal, 0, 0), (ref, other, 0, 0), (ref, journal, 1, 0),
                (ref, journal, 0, 1), (replace(ref, checkpoint="0"*64), journal, 0, 0)):
            with self.assertRaises((ValueError, OSError)):
                self.prepare(binding, source, scene, scenario)
        args = self.prepare(ref, journal)
        with self.assertRaises(ValueError):
            runner.run(**(args | {"account_ref": None}))
        self.assertFalse((ref.root / "0.begin").exists())

    def test_no_second_plan_or_stale_head(self):
        ref, journal = self.start()
        first, second = self.prepare(ref, journal), self.prepare(ref, journal)
        receipt = runner.run(**first)
        with self.assertRaises(ValueError):
            runner.run(**second)
        with self.assertRaises(ValueError):
            self.prepare(ref, journal, 1)
        with self.assertRaises(ValueError):
            capital.initialize(self.directory(), scenario=0, journal=journal)
        self.assertEqual(self.recover(first, receipt, None), "blocked_review")
        self.assertEqual(journal.snapshot().closed_count, 1)
        new = replace(ref, checkpoint=receipt["capital_checkpoint"])
        args = self.prepare(new, journal, 1)
        runner.run(**args)
        self.assertEqual(self.recover(first, receipt, ref), "blocked_review")

    def test_no_retry_after_interrupted_settlement(self):
        ref, journal = self.start()
        args = self.prepare(ref, journal)
        with patch.object(capital, "finish", side_effect=OSError("power cut")):
            with self.assertRaises(OSError):
                runner.run(**args)
        self.assertEqual(journal.snapshot().closed_count, 1)
        self.assertTrue((ref.root / "0.begin").exists())
        self.assertFalse((ref.root / "0.end").exists())
        with self.assertRaises(ValueError):
            runner.run(**args)
        with self.assertRaises(ValueError):
            self.prepare(ref, journal)

    def test_tampered_pending_claim_blocks_reservation(self):
        ref, journal = self.start()
        args = self.prepare(ref, journal)
        actual = runner.SupervisorChannel.check

        def corrupt(channel):
            probe = actual(channel)
            (ref.root / "0.begin").write_bytes(b"{}")
            return probe

        with patch.object(runner.SupervisorChannel, "check", corrupt):
            with self.assertRaises(ValueError):
                runner.run(**args)
        self.assertEqual(journal.snapshot().checkpoint.sequence, 1)
        self.assertFalse((ref.root / "0.end").exists())

    def test_tampered_outcome_blocks_recovery_and_successor(self):
        ref, journal = self.start()
        args = self.prepare(ref, journal)
        receipt = runner.run(**args)
        end = ref.root / "0.end"
        end.write_bytes(end.read_bytes().replace(b'"peak_usd":"2500"', b'"peak_usd":"3500"'))
        self.assertEqual(self.recover(args, receipt, ref), "blocked_review")
        with self.assertRaises(ValueError):
            self.prepare(replace(ref, checkpoint=receipt["capital_checkpoint"]), journal, 1)

    def test_settled_peak_and_drawdown_survive_recovery_in_balance(self):
        state = capital._state(2500, 2500, 0)
        for net in ("5.03", "-3.5", "1.75"):
            state = capital._advance(state, net)
        self.assertEqual(state, dict(balance_usd="2503.28", peak_usd="2505.03",
                                     drawdown_usd="1.75", max_drawdown_usd="3.5"))
        a = capital.account(1500000000000, state)
        self.assertEqual(a.equity, D("2503.28"))
        self.assertEqual(a.day_start_equity, a.equity)
        self.assertEqual(a.free_margin, a.equity)
        self.assertEqual(a.peak_equity, D("2505.03"))
        self.assertEqual(a.minimum_units, fx.PROFILE["minimum"])
        self.assertEqual(a.margin_rate, D("0.0001"))
