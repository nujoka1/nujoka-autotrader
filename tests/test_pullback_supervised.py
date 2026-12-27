"""Generated fixtures only: the supervisor cannot authorize a hypothetical fill."""
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from autotrader.pullback_supervised import DenyOnlySupervisedPullbackCase
from autotrader.supervisor_channel import SupervisorChannel
from autotrader.supervisor_health import Heartbeat
from autotrader.supervisor_runtime import publish, read_clock
from test_pullback_confirmation import quote
from test_pullback_execution import PRIMARY, COSTS, TIMING, account
from test_pullback_loss import journal
from test_pullback_news import CONFIRM, form, confirm, timeline


class SupervisedBoundaryTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.journal = journal(root / "pullback-loss-fixture")
        self.addCleanup(self.journal.close)
        self.root = root / "supervisor"
        self.root.mkdir(mode=0o700)
        self.heartbeat(1)
        self.channel = SupervisorChannel.launch(self.root)
        self.addCleanup(self.channel.close)

    def heartbeat(self, sequence):
        now = read_clock()
        publish(self.root / "worker.json", asdict(
            Heartbeat(now, sequence, now.monotonic_ms, now.utc_ms)))

    def prepare(self):
        cal = timeline()
        case = DenyOnlySupervisedPullbackCase(
            PRIMARY, COSTS, TIMING, cal, journal=self.journal,
            case_id="supervised-fixture", channel=self.channel)
        with patch("test_pullback_news.NewsGatedPullbackExecutionCase", return_value=case):
            _, _, bar, peak = form(cal)
        r, bar = confirm(case, bar, peak)
        self.assertEqual(r.status, "entry_pending")
        self.assertIsNone(r.supervisor_probe)
        return case, bar

    def attempt(self, case, bar):
        checkpoint = self.journal.snapshot().checkpoint
        r = case.update_quote(quote(CONFIRM + 100, bar.close_x2),
                              account=account(CONFIRM + 100))
        self.assertEqual((r.status, r.reason), ("entry_rejected", "supervisor_deny_only"))
        self.assertTrue(r.sizing.risk.allowed)
        self.assertIsNone(r.position)
        self.assertIsNone(r.trade)
        self.assertIsNone(self.journal.snapshot().active_case_id)
        self.assertEqual(self.journal.snapshot().checkpoint, checkpoint)
        self.assertFalse(r.trading_authorized)
        return r

    def test_healthy_child_still_denies_before_reservation(self):
        case, bar = self.prepare()
        self.heartbeat(2)
        r = self.attempt(case, bar)
        self.assertTrue(r.supervisor_probe.reachable)
        self.assertTrue(r.supervisor_probe.healthy)
        self.assertEqual(r.supervisor_probe.reason, "persistent_halt")

    def test_killed_child_denies_before_reservation(self):
        case, bar = self.prepare()
        self.channel._process.kill()
        self.channel._process.wait(timeout=5)
        r = self.attempt(case, bar)
        self.assertFalse(r.supervisor_probe.reachable)

    def test_probe_exception_denies_before_reservation(self):
        case, bar = self.prepare()
        with patch.object(SupervisorChannel, "check", side_effect=OSError("fixture")):
            r = self.attempt(case, bar)
        self.assertEqual(r.supervisor_probe.reason, "supervisor_probe_failed")

    def test_malformed_probe_denies_before_reservation(self):
        case, bar = self.prepare()
        with patch.object(SupervisorChannel, "check", return_value={"healthy": True}):
            r = self.attempt(case, bar)
        self.assertEqual(r.supervisor_probe.reason, "supervisor_probe_failed")

    def test_risk_rejection_occurs_before_supervisor_probe(self):
        case, bar = self.prepare()
        checkpoint = self.journal.snapshot().checkpoint
        from decimal import Decimal
        with patch.object(SupervisorChannel, "check") as check:
            r = case.update_quote(quote(CONFIRM + 100, bar.close_x2),
                                  account=account(CONFIRM + 100, Decimal(100)))
        check.assert_not_called()
        self.assertEqual(r.status, "entry_rejected")
        self.assertIsNone(r.supervisor_probe)
        self.assertIsNone(r.position)
        self.assertEqual(self.journal.snapshot().checkpoint, checkpoint)

    def test_rejected_entry_cannot_retry_even_if_market_continues(self):
        case, bar = self.prepare()
        self.attempt(case, bar)
        with patch.object(SupervisorChannel, "check") as check:
            r = case.update_quote(quote(CONFIRM + 200, bar.close_x2),
                                  account=account(CONFIRM + 200))
        check.assert_not_called()
        self.assertEqual(r.status, "entry_rejected")
        self.assertIsNone(r.position)
