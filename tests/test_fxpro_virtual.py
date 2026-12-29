"""Offline broker-profile checks with test-only keys and generated quotes."""
from dataclasses import replace
from decimal import Decimal as D, localcontext
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import test_paper_fixture as helpers
from autotrader import fxpro_virtual as v, paper_fixture as runner
from autotrader.paper_release_policy import identity
from autotrader.pullback_loss_journal import LossJournal
from autotrader.pullback_news import NewsGatedPullbackExecutionCase
from autotrader.pullback_research_protocol import KEY, PRIMARY, SCENARIOS, SCENES
from autotrader.pullback_research_tapes import generate
from autotrader.risk_receipt import _encode


class ContractTests(TestCase):
    def test_opening_round_trip_commission(self):
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(v.commission(1000, 106247), D("0.0743729"))
            self.assertEqual(v.commission(100000, 110000), D("7.70"))

    def test_grid_and_bounds(self):
        for n in (True, 0, -1000, 999, 1001, 50001000, 1000.0):
            with self.assertRaises(ValueError):
                v.commission(n, 110000)
        for price in (True, 0, -1, 1.25):
            with self.assertRaises(ValueError):
                v.commission(1000, price)

    def test_rollovers(self):
        self.assertEqual(v.swap(1000, 1, ()), D(0))
        self.assertEqual(v.swap(1000, 1, (2,)), D("-.267"))
        self.assertEqual(v.swap(1000, -1, (0, 2)), D(".076"))
        for day in (True, -1, 5, 6):
            with self.assertRaises(ValueError):
                v.swap(1000, 1, (day,))

    def test_no_external_equity_injection(self):
        with patch.object(v, "_account", return_value=replace(v._account(1500000000000),
                          equity=D(10000000), free_margin=D(10000000))):
            a = v.account(1500000000000, {"balance_usd": 100})
            with self.assertRaises(ValueError):
                v.account(1500000000000, {"balance_usd": 10000000})
        self.assertEqual((a.equity, a.peak_equity, a.day_start_equity, a.free_margin), (100,)*4)
        self.assertEqual(a.margin_rate, D(".0001"))
        self.assertEqual(a.maximum_units, 50000000)


class VirtualTests(TestCase):
    setUpClass = classmethod(helpers.GeneratedFixtureTests.setUpClass.__func__)
    signed = helpers.GeneratedFixtureTests.signed

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.ledger = self.base / "account"
        self.ledger.mkdir(mode=0o700)
        self.ref = v.initialize(self.ledger, scenario=0)

    def prepare(self, scene, ref, scenario=0, equity=100):
        tmp = TemporaryDirectory(dir=self.base)
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        root = base / "runtime"
        root.mkdir(mode=0o700)
        cfg = SCENARIOS[scenario]
        tape = generate(SCENES[scene], cfg)
        policy = NewsGatedPullbackExecutionCase(
            PRIMARY, cfg.costs, cfg.timing, tape.timeline).report().policy_sha256
        journal = LossJournal(base / "pullback-loss-fixture", journal_id="virtual-fixture",
                              scope_sha256=policy, mode="two_loss_latch", reset_key=KEY,
                              now_ms=tape.events[0].available_ms)
        self.addCleanup(journal.close)
        plan = runner.provision(root, journal=journal, scene=scene, scenario=scenario,
                                equity=equity, trust_sha256=identity(self.trust), account_ref=ref)
        return dict(root=root, journal=journal, envelope=_encode(self.signed(plan)),
                    expected_plan_sha256=identity(plan), trust=_encode(self.trust),
                    expected_trust_sha256=identity(self.trust), account_ref=ref)

    def test_persistent_two_scenes(self):
        args = self.prepare(0, self.ref)
        r = runner.run(**args)
        self.assertEqual(r["reason"], "minimum_exceeds_budget")
        self.assertEqual(r["equity_usd"], 100)
        self.assertIsNone(r["trade"])
        self.assertFalse(r["trading_authorized"] or r["paper_authorized"] or r["retry_authorized"])
        m = r["minimum"]
        self.assertTrue(m["margin_blocked"] and m["broker_risk_blocked"])
        u = {k: Fraction(x) for k, x in m["usd"].items()}
        self.assertEqual(u["risk_budget"], Fraction(1, 4))
        self.assertEqual(u["policy_margin"], 10000*u["broker_margin"])
        self.assertEqual(u["broker_model_loss"], sum(u[k] for k in (
            "commission", "spread", "slippage", "mark_to_stop", "gap_and_extra")))
        pins = dict(expected_plan_sha256=args["expected_plan_sha256"],
                    expected_receipt_sha256=identity(r))
        self.assertEqual(runner.recover(args["root"], **pins)["status"], "blocked_review")
        self.assertEqual(runner.recover(args["root"], **pins, account_ref=self.ref)["status"],
                         "acknowledged")
        next_ref = v.AccountRef(self.ledger, r["virtual_checkpoint"])
        with self.assertRaises(ValueError):
            v.inspect(self.ref, 1, 0)
        second = runner.run(**self.prepare(1, next_ref))
        self.assertEqual(second["virtual_previous"], r["virtual_checkpoint"])
        self.assertEqual(second["minimum"]["side"], -1)
        self.assertEqual(second["equity_usd"], 100)
        self.assertNotEqual(second["virtual_checkpoint"], r["virtual_checkpoint"])

    def test_reject_wrong_scope_and_order(self):
        for scene, scenario in ((1, 0), (0, 1)):
            with self.assertRaises((ValueError, OSError)):
                v.inspect(self.ref, scene, scenario)
        with self.assertRaises(ValueError):
            self.prepare(0, self.ref, equity=10000)
        args = self.prepare(0, self.ref)
        with self.assertRaises(ValueError):
            runner.run(**(args | {"account_ref": None}))
        self.assertFalse((args["root"] / "attempt").exists())

    def test_changed_account(self):
        args = self.prepare(0, self.ref)
        path = self.ledger / "account.json"
        path.write_bytes(path.read_bytes().replace(b'"balance_usd":100', b'"balance_usd":10000000'))
        with self.assertRaises(ValueError):
            runner.run(**args)
        self.assertFalse((args["root"] / "attempt").exists())

    def test_interrupted_terminal_blocks_both_roots(self):
        args = self.prepare(0, self.ref)
        other = self.prepare(0, self.ref)
        with patch.object(v, "finish", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            runner.run(**args)
        with self.assertRaises(ValueError):
            runner.run(**other)
        self.assertFalse((other["root"] / "attempt").exists())
        with self.assertRaises(ValueError):
            v.initialize(self.ledger, scenario=0)

    def test_duplicate_claim_and_corrupt_end(self):
        args = self.prepare(0, self.ref)
        other = self.prepare(0, self.ref)
        r = runner.run(**args)
        with self.assertRaises(ValueError):
            runner.run(**other)
        (self.ledger / "0.end").write_bytes(b"{}")
        result = runner.recover(args["root"], expected_plan_sha256=args["expected_plan_sha256"],
                                expected_receipt_sha256=identity(r), account_ref=self.ref)
        self.assertEqual(result["status"], "blocked_review")

    def test_two_plans_race_for_same_scene(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        args = [self.prepare(0, self.ref) for _ in range(2)]
        meet = Barrier(2)
        original = v.claim

        def race(*params):
            meet.wait(timeout=10)
            return original(*params)

        def attempt(kw):
            try:
                return runner.run(**kw)["reason"]
            except (ValueError, FileExistsError):
                return "blocked"

        with patch.object(v, "claim", side_effect=race), ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(list(pool.map(attempt, args)), ["minimum_exceeds_budget", "blocked"])
        self.assertEqual(sum((kw["root"] / "attempt").exists() for kw in args), 1)

    def test_three_persistent_paths(self):
        for index, cfg in enumerate(SCENARIOS):
            path = self.base / cfg.name
            path.mkdir(mode=0o700)
            ref = v.initialize(path, scenario=index)
            reasons = []
            for scene in range(len(SCENES)):
                args = self.prepare(scene, ref, scenario=index)
                receipt = runner.run(**args)
                self.assertEqual(receipt["status"], "entry_rejected")
                self.assertIsNone(receipt["trade"])
                self.assertEqual(receipt["equity_usd"], 100)
                reasons.append(receipt["reason"])
                if receipt["reason"] == "minimum_exceeds_budget":
                    m = receipt["minimum"]
                    self.assertTrue(m["broker_risk_blocked"] and m["margin_blocked"])
                else:
                    self.assertIsNone(receipt["minimum"])
                recovered = runner.recover(args["root"], expected_plan_sha256=args["expected_plan_sha256"],
                                           expected_receipt_sha256=identity(receipt), account_ref=ref)
                self.assertEqual(recovered["status"], "acknowledged")
                ref = v.AccountRef(path, receipt["virtual_checkpoint"])
                args["journal"].close()
            self.assertCountEqual(reasons, ["minimum_exceeds_budget"]*8 + [
                "news_formation_blocked", "news_formation_unverified"])
