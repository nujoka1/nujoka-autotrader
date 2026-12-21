"""Independent process and challenge protocol tests with synthetic clocks only."""
import signal
import socket
import tempfile
import time
import unittest
from dataclasses import asdict, replace
from decimal import Decimal as D
from pathlib import Path

from autotrader.supervisor_channel import (
    SupervisorChannel, MAX_PACKET, PROTOCOL, _decode_reply, _encode,
    receive_challenge,
)
from autotrader.supervisor_health import Clock, Heartbeat
from autotrader.supervisor_runtime import publish, read_clock
from autotrader.supervisor_interlock import halt_status, assess_worker_channel
from autotrader.risk_gate import Snapshot, Policy, assess
from autotrader.supervisor_process import publication_fresh, read_bounded


class ChallengeProtocolTests(unittest.TestCase):
    def setUp(self):
        boot = "12345678-1234-1234-1234-123456789abc"
        self.before = Clock(boot, 100, 10000)
        self.stamp = Clock(boot, 120, 10020)
        self.after = Clock(boot, 140, 10040)
        self.nonce = b"a" * 32
        self.publication = {
            "protocol": "supervisor_fixture_v1", "clock": asdict(self.stamp),
            "health": {"healthy": True, "reasons": [], "reconciliation_required": False},
            "halted": True, "trading_authorized": False,
        }

    def packet(self):
        return _encode({"protocol": PROTOCOL, "nonce": self.nonce.hex(),
                        "publication": self.publication})

    def decode(self, packet=None, nonce=None):
        return _decode_reply(self.packet() if packet is None else packet,
                             self.nonce if nonce is None else nonce, self.before, self.after)

    def test_valid_reply_is_never_admission(self):
        answer = self.decode()
        self.assertTrue(answer.reachable)
        self.assertTrue(answer.healthy)
        self.assertFalse(answer.allowed)
        self.assertFalse(answer.trading_authorized)
        self.assertEqual(answer.reason, "persistent_halt")

    def test_replay_to_new_nonce_rejected(self):
        with self.assertRaisesRegex(ValueError, "mismatched"):
            self.decode(nonce=b"b" * 32)

    def test_prechallenge_sample_rejected_even_if_fresh(self):
        self.publication["clock"] = asdict(Clock(self.before.boot, 99, 9999))
        with self.assertRaisesRegex(ValueError, "challenge interval"):
            self.decode()

    def test_boot_mismatch_and_future_sample_rejected(self):
        for stamp in (Clock("22345678-1234-1234-1234-123456789abc", 120, 10020),
                      Clock(self.before.boot, 141, 10041)):
            with self.subTest(stamp=stamp):
                self.publication["clock"] = asdict(stamp)
                with self.assertRaises(ValueError):
                    self.decode()

    def test_forged_authority_and_contradictory_health_rejected(self):
        self.publication["trading_authorized"] = True
        with self.assertRaises(ValueError):
            self.decode()
        self.publication["trading_authorized"] = False
        self.publication["halted"] = False
        with self.assertRaises(ValueError):
            self.decode()
        self.publication["halted"] = True
        self.publication["health"]["reasons"] = ["timeout"]
        with self.assertRaisesRegex(ValueError, "contradictory"):
            self.decode()

    def test_unhealthy_reply_denies(self):
        self.publication["health"] = {"healthy": False, "reasons": ["timeout"],
                                      "reconciliation_required": True}
        answer = self.decode()
        self.assertTrue(answer.reachable)
        self.assertFalse(answer.healthy)
        self.assertFalse(answer.allowed)
        self.assertFalse(answer.trading_authorized)

    def test_malformed_duplicate_and_oversized_packets_rejected(self):
        for packet in (b"", b" " * (MAX_PACKET + 1), self.packet() + b" ",
                       b'{"protocol":"a","protocol":"b"}', b"[NaN]"):
            with self.subTest(packet=packet[:50]), self.assertRaises(ValueError):
                self.decode(packet)

    def test_server_rejects_malformed_challenge_and_detects_eof(self):
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with a, b:
            a.send(b"short")
            with self.assertRaises(ValueError):
                receive_challenge(b, 100)
            a.close()
            with self.assertRaises(EOFError):
                receive_challenge(b, 100)


class IndependentChannelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.heartbeat()

    def heartbeat(self, sequence=1):
        now = read_clock()
        publish(self.root / "worker.json", asdict(
            Heartbeat(now, sequence, now.monotonic_ms, now.utc_ms)))

    def launch(self):
        channel = SupervisorChannel.launch(self.root)
        self.addCleanup(channel.close)
        return channel

    def fresh(self, channel):
        result = channel.check(timeout_ms=2000)
        self.assertTrue(result.reachable, result)
        self.assertTrue(result.healthy, result)
        self.assertFalse(result.allowed)
        self.assertFalse(result.trading_authorized)
        self.assertEqual(result.reason, "persistent_halt")
        return result

    def test_real_child_fresh_challenge_and_duplicate_monitor_ownership(self):
        channel = self.launch()
        self.fresh(channel)
        self.heartbeat(2)
        self.fresh(channel)
        second = SupervisorChannel.launch(self.root)
        self.addCleanup(second.close)
        self.assertFalse(second.check(timeout_ms=1000).reachable)
        self.assertEqual(halt_status(self.root), "persistent_halt")
        self.fresh(channel)

    def test_killed_supervisor_denies_even_with_fresh_cached_publication(self):
        channel = self.launch()
        self.fresh(channel)
        channel._process.kill()
        channel._process.wait(timeout=5)
        self.assertTrue(publication_fresh(self.root / "health.json", read_clock()))
        answer = channel.check(timeout_ms=500)
        self.assertFalse(answer.reachable)
        self.assertFalse(answer.allowed)
        self.assertEqual(answer.reason, "supervisor_unavailable")

    def test_stopped_supervisor_times_out_and_never_rearms(self):
        channel = self.launch()
        self.fresh(channel)
        channel._process.send_signal(signal.SIGSTOP)
        try:
            self.assertTrue(publication_fresh(self.root / "health.json", read_clock()))
            start = time.monotonic()
            result = channel.check(timeout_ms=200)
            self.assertLess(time.monotonic() - start, 1.5)
            self.assertFalse(result.reachable)
            self.assertFalse(result.trading_authorized)
            self.assertEqual(result.reason, "supervisor_probe_failed")
        finally:
            if channel._process.poll() is None:
                channel._process.send_signal(signal.SIGCONT)
        self.assertEqual(channel.check().reason, "supervisor_unavailable")

    def test_frozen_worker_is_monitored_without_client_requests(self):
        channel = self.launch()
        self.fresh(channel)
        # The worker stops producing heartbeats. Independent monitor still
        # evaluates the existing quote-age policy with real host time.
        self.assertEqual(channel._process.wait(timeout=8), 1)
        self.assertFalse(read_bounded(self.root / "health.json")["health"]["healthy"])
        self.assertTrue((self.root / "faults.sqlite").is_file())
        self.assertEqual(halt_status(self.root), "persistent_halt")
        self.assertFalse(channel.check().reachable)

    def test_missing_halt_record_cannot_produce_healthy_reply(self):
        channel = self.launch()
        self.fresh(channel)
        (self.root / "halt.json").unlink()
        self.assertFalse(channel.check().reachable)
        self.assertFalse((self.root / "halt.json").exists())

    def test_invalid_timeout_and_busy_check_deny(self):
        channel = self.launch()
        self.assertEqual(channel.check(timeout_ms=True).reason, "invalid_probe_timeout")
        with channel._guard:
            answer = channel.check()
            self.assertFalse(answer.allowed)
            self.assertEqual(answer.reason, "probe_busy")
        self.fresh(channel)

    def test_directory_link_rejected_before_process_launch(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "not be linked"):
            SupervisorChannel.launch(alias)

    def snapshot(self):
        t=read_clock().utc_ms
        return Snapshot(D(10000),D(10000),D(10000),D(10000),
                        D("1.10000"),D("1.10002"),D(1000),D(1000),D(100000),
                        D(".0333333333"),D(".001"),D(".00015"),t,t,t,
                        reconciled=True,demo=True,halted=False,flat=True)

    def test_healthy_process_and_eligible_risk_still_deny_entry(self):
        channel=self.launch()
        snap=self.snapshot()
        self.assertTrue(assess(snap,Policy()).allowed)
        result=assess_worker_channel(channel,snap,Policy())
        self.assertFalse(result.allowed)
        self.assertFalse(result.trading_authorized)
        self.assertEqual(result.reason,"persistent_halt")

    def test_entry_preview_rejects_stale_quote_account_and_future_context(self):
        channel=self.launch()
        for key in ("quote_ms","account_ms"):
            snap=self.snapshot()
            result=assess_worker_channel(channel,replace(snap,**{key:snap.now_ms-2001}),Policy())
            self.assertFalse(result.allowed)
            self.assertEqual(result.reason,"risk:stale_or_future_state")
        snap=self.snapshot()
        result=assess_worker_channel(channel,replace(snap,now_ms=snap.now_ms+10000),Policy())
        self.assertEqual(result.reason,"risk_context_mismatch")

    def test_dispatch_preview_cannot_use_cached_file_or_arbitrary_channel(self):
        channel=self.launch()
        self.fresh(channel)
        channel._process.kill()
        channel._process.wait(timeout=5)
        result=assess_worker_channel(channel,self.snapshot(),Policy())
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason,"supervisor_unavailable")
        result=assess_worker_channel(object(),self.snapshot(),Policy())
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason,"supervisor_channel_required")
