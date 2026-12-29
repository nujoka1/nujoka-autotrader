"""Generated-only integration. Ephemeral fixture signers, no external input."""
from dataclasses import asdict
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from autotrader import paper_fixture as fixture
from autotrader.paper_release_policy import PROTOCOL, identity, signing_bytes
from autotrader.pullback_loss_journal import LossJournal
from autotrader.pullback_news import NewsGatedPullbackExecutionCase
from autotrader.pullback_research_protocol import KEY, PRIMARY, SCENARIOS, SCENES
from autotrader.pullback_research_tapes import generate
from autotrader.risk_receipt import _encode
from autotrader.signed_trial_review import OPENSSL
from autotrader.supervisor_channel import ProbeResult, SupervisorChannel
from autotrader.supervisor_interlock import halt_status


class GeneratedFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.keys = {}
        cls.trust = {"protocol": PROTOCOL, "keys": {}, "revoked": []}
        for role in ("proposer", "reviewer"):
            private = cls.root / (role + ".pem")
            public = cls.root / (role + ".der")
            subprocess.run([OPENSSL, "genpkey", "-algorithm", "ED25519", "-out", str(private)],
                           check=True, capture_output=True, timeout=5)
            subprocess.run([OPENSSL, "pkey", "-in", str(private), "-pubout", "-outform", "DER",
                            "-out", str(public)], check=True, capture_output=True, timeout=5)
            cls.keys[role] = private
            cls.trust["keys"][role] = {"principal": "test-" + role,
                                      "public_der_hex": public.read_bytes().hex()}

    def signed(self, plan):
        message = self.root / "message"
        message.write_bytes(signing_bytes(plan))
        signatures = {}
        for role, key in self.keys.items():
            sig = self.root / (role + ".sig")
            subprocess.run([OPENSSL, "pkeyutl", "-sign", "-inkey", str(key),
                            "-rawin", "-in", str(message), "-out", str(sig)],
                           check=True, capture_output=True, timeout=5)
            signatures[role] = sig.read_bytes().hex()
        return {"plan": plan, "signatures": signatures}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.runtime = self.base / "runtime"
        self.runtime.mkdir(mode=0o700)
        self.attempt = self.runtime / "attempt"

    def prepare(self, scene=0, scenario=0, equity=10000):
        cfg = SCENARIOS[scenario]
        tape = generate(SCENES[scene], cfg)
        policy = NewsGatedPullbackExecutionCase(
            PRIMARY, cfg.costs, cfg.timing, tape.timeline).report().policy_sha256
        self.journal = LossJournal(self.base / "pullback-loss-fixture",
                                   journal_id="generated-fixture", scope_sha256=policy,
                                   mode="two_loss_latch", reset_key=KEY,
                                   now_ms=tape.events[0].available_ms)
        self.addCleanup(self.journal.close)
        plan = fixture.provision(self.runtime, journal=self.journal, scene=scene,
                                 scenario=scenario, equity=equity, trust_sha256=identity(self.trust))
        self.plan = plan
        self.args = dict(journal=self.journal, envelope=_encode(self.signed(plan)),
                         expected_plan_sha256=identity(plan), trust=_encode(self.trust),
                         expected_trust_sha256=identity(self.trust))

    def execute(self):
        result = fixture.run(self.runtime, **self.args)
        self.assertFalse(result["paper_authorized"] or result["trading_authorized"]
                         or result["retry_authorized"])
        self.assertEqual(result["order_state"], "no_order_created")
        self.assertEqual(halt_status(self.attempt / "monitor"), "persistent_halt")
        self.assertEqual(result["checkpoint"], asdict(self.journal.snapshot().checkpoint))
        self.assertIsNone(self.journal.snapshot().active_case_id)
        return result

    def recover(self, receipt):
        return fixture.recover(self.runtime, expected_plan_sha256=identity(self.plan),
                               expected_receipt_sha256=identity(receipt))["status"]

    def test_real_child_stop_and_recovery(self):
        self.prepare()
        result = self.execute()
        self.assertEqual(result["review"], "fixture_review_eligible_halted")
        self.assertEqual(result["status"], "closed")
        self.assertEqual(result["trade"]["exit_reason"], "stop")
        self.assertEqual(self.journal.snapshot().consecutive_losses, 1)
        self.assertEqual(self.recover(result), "acknowledged")
        with self.assertRaises(ValueError):
            self.execute()
        (self.attempt / "terminal.json").write_bytes(b"{}")
        self.assertEqual(self.recover(result), "blocked_review")

    def test_target_under_adverse_timing(self):
        self.prepare(scene=2, scenario=2)
        self.assertEqual(self.execute()["trade"]["exit_reason"], "target")

    def test_small_equity(self):
        self.prepare(equity=100)
        with patch.object(SupervisorChannel, "launch") as launch:
            result = self.execute()
            launch.assert_not_called()
        self.assertEqual(result["reason"], "minimum_exceeds_budget")
        self.assertIsNone(result["trade"])

    def test_news(self):
        self.prepare(scene=4)
        with patch.object(SupervisorChannel, "launch") as launch:
            self.assertEqual(self.execute()["reason"], "news_formation_blocked")
            launch.assert_not_called()

    def test_supervisor_denial_spent(self):
        self.prepare()
        with patch.object(SupervisorChannel, "check",
                          return_value=ProbeResult(False, False, "timeout")) as check:
            result = self.execute()
            self.assertEqual(result["reason"], "rejected_by_supervisor")
            with self.assertRaises(ValueError):
                self.execute()
            check.assert_called_once()
        self.assertEqual(self.journal.snapshot().checkpoint.sequence, 1)

    def test_wrong_signature_before_claim(self):
        self.prepare()
        bad = self.signed(self.plan)
        bad["signatures"]["reviewer"] = "0"*128
        self.args["envelope"] = _encode(bad)
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.attempt.exists())

    def test_changed_journal_during_challenge(self):
        self.prepare()
        def corrupt():
            (self.base / "pullback-loss-fixture" / "00000001.json").write_bytes(b"{}")
            return ProbeResult(True, True, "persistent_halt")
        with patch.object(SupervisorChannel, "check", side_effect=corrupt), \
                patch.object(LossJournal, "reserve") as reserve, self.assertRaises(ValueError):
            self.execute()
        reserve.assert_not_called()
        self.assertFalse((self.attempt / "terminal.json").exists())

    def test_interruption_after_close_never_retries(self):
        self.prepare()
        write = fixture._write
        def interrupted(fd, name, payload):
            if name == "terminal.json":
                raise OSError("interrupted")
            write(fd, name, payload)
        with patch.object(fixture, "_write", side_effect=interrupted), self.assertRaises(OSError):
            self.execute()
        self.assertEqual(self.journal.snapshot().closed_count, 1)
        self.assertEqual(self.recover({}), "blocked_review")
        with self.assertRaises(ValueError):
            self.execute()

    def test_expired_plan_cannot_claim(self):
        from dataclasses import replace
        self.prepare()
        clock = replace(fixture.read_clock(), utc_ms=self.plan["expires_ms"])
        with patch.object(fixture, "read_clock", return_value=clock), self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.attempt.exists())

    def test_expiry_during_challenge(self):
        from dataclasses import replace
        self.prepare()
        clock = fixture.read_clock()
        expired = replace(clock, utc_ms=self.plan["expires_ms"])
        with patch.object(fixture, "read_clock", side_effect=[clock, clock, expired]), \
                patch.object(LossJournal, "reserve") as reserve:
            result = self.execute()
            self.assertEqual(result["review"], "blocked")
            reserve.assert_not_called()

    def test_concurrent_claim(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        self.prepare()
        entered, resume = Event(), Event()
        check = SupervisorChannel.check

        def pause(channel):
            entered.set()
            if not resume.wait(5):
                raise TimeoutError("test")
            return check(channel)

        with patch.object(SupervisorChannel, "check", pause), ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.execute)
            try:
                self.assertTrue(entered.wait(10))
                with self.assertRaises(ValueError):
                    self.execute()
            finally:
                resume.set()
            self.assertEqual(first.result(timeout=10)["status"], "closed")
        self.assertEqual(self.journal.snapshot().closed_count, 1)

    def test_missing_halt_after_probe(self):
        self.prepare()
        def remove_halt():
            (self.attempt / "monitor" / "halt.json").unlink()
            return ProbeResult(True, True, "persistent_halt")
        with patch.object(SupervisorChannel, "check", side_effect=remove_halt), \
                patch.object(LossJournal, "reserve") as reserve, self.assertRaises(ValueError):
            self.execute()
        reserve.assert_not_called()
        self.assertEqual(self.recover({}), "blocked_review")

    def test_adverse_costs_close(self):
        self.prepare(scenario=1)
        result = self.execute()
        self.assertEqual(result["status"], "closed")
        self.assertTrue(result["evidence"]["probe"]["healthy"])
        self.assertEqual(result["checkpoint"]["sequence"], 3)
