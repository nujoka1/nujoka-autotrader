"""Synthetic denial evidence and restart tests; never reads market history."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from autotrader.pullback_denial import DenialStore, PersistentDenyOnlyPullbackCase
from autotrader.supervisor_channel import ProbeResult, SupervisorChannel
import test_pullback_supervised as supervised_tests
from test_pullback_confirmation import quote
from test_pullback_execution import PRIMARY, COSTS, TIMING, account
from test_pullback_news import CONFIRM, form, confirm, timeline

POLICY = "a" * 64


class DenialStoreTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = DenialStore(self.root)

    def assert_blocked(self, status, case="case", policy=POLICY):
        result = self.store.recover(case, policy)
        self.assertEqual(result.status, status)
        self.assertFalse(result.retry_authorized)
        self.assertFalse(result.trading_authorized)

    def test_durable_denial_and_duplicate(self):
        with self.store.begin("case", POLICY) as finish:
            finish(ProbeResult(True, True, "persistent_halt"))
        self.assert_blocked("DENIED_RECORDED")
        with self.assertRaises(FileExistsError):
            with self.store.begin("case", POLICY):
                self.fail("duplicate claim")
        self.assert_blocked("MISSING_OR_AMBIGUOUS_BLOCKED", policy="b"*64)

    def test_idempotent_final_and_reopened_confirmation(self):
        probe = ProbeResult(True, True, "persistent_halt")
        with self.store.begin("case", POLICY) as finish:
            claim = next(self.root.iterdir())
            begin = json.loads((claim / "begin.json").read_bytes())
            self.assertEqual(begin["state"], "blocked_before_supervisor_evidence")
            self.assertEqual(begin["order_state"], "no_order_created")
            self.assertFalse(begin["retry_authorized"])
            finish(probe)
            final = claim / "denied.json"
            original = final.read_bytes()
            inode = final.stat().st_ino
            mtime = final.stat().st_mtime_ns
            finish(probe)
            with self.assertRaises(ValueError):
                finish(ProbeResult(False, False, "conflict"))
        reopened = DenialStore(self.root)
        self.assertEqual(reopened.confirm_denial("case", POLICY, probe).status,
                         "DENIED_RECORDED")
        with self.assertRaises(ValueError):
            reopened.confirm_denial("case", POLICY, ProbeResult(False, False, "conflict"))
        self.assertEqual(final.read_bytes(), original)
        self.assertEqual(final.stat().st_ino, inode)
        self.assertEqual(final.stat().st_mtime_ns, mtime)
        self.assertEqual(set(os.listdir(claim)), {"begin.json", "denied.json"})
        receipt = json.loads(original)
        self.assertEqual(receipt["state"], "rejected_by_supervisor")
        self.assertEqual(receipt["order_state"], "no_order_created")
        self.assertFalse(receipt["retry_authorized"])

    def test_confirmation_cannot_finalize_interruption(self):
        probe = ProbeResult(False, False, "fixture")
        with self.store.begin("case", POLICY):
            pass
        claim = next(self.root.iterdir())
        with self.assertRaises(ValueError):
            DenialStore(self.root).confirm_denial("case", POLICY, probe)
        self.assertEqual(set(os.listdir(claim)), {"begin.json"})
        self.assert_blocked("INTERRUPTED_BLOCKED")

    def test_identical_write_after_failed_final_sync(self):
        probe = ProbeResult(False, False, "fixture")
        with self.store.begin("case", POLICY) as finish:
            real_fsync = os.fsync
            with patch("autotrader.pullback_denial.os.fsync", side_effect=OSError("fixture")):
                with self.assertRaises(OSError):
                    finish(probe)
            final = next(self.root.iterdir()) / "denied.json"
            original = final.read_bytes()
            with patch("autotrader.pullback_denial.os.fsync", wraps=real_fsync) as sync:
                finish(probe)
                self.assertGreaterEqual(sync.call_count, 2)
            self.assertEqual(final.read_bytes(), original)
        self.assert_blocked("DENIED_RECORDED")

    def test_missing_malformed_and_partial_evidence(self):
        self.assert_blocked("MISSING_OR_AMBIGUOUS_BLOCKED")
        name = hashlib.sha256(b"case").hexdigest()
        claim = self.root / name
        claim.mkdir(mode=0o700)
        self.assert_blocked("MISSING_OR_AMBIGUOUS_BLOCKED")
        with self.assertRaises(FileExistsError):
            with self.store.begin("case", POLICY):
                self.fail("empty claim reused")
        p = claim / "begin.json"
        p.write_text("{")
        p.chmod(0o600)
        self.assert_blocked("MISSING_OR_AMBIGUOUS_BLOCKED")

    def test_actual_process_exit_before_or_after_final(self):
        script = """
import os, sys
from autotrader.pullback_denial import DenialStore
from autotrader.supervisor_channel import ProbeResult
with DenialStore(sys.argv[1]).begin(sys.argv[2], 'a'*64) as finish:
    if sys.argv[2] == 'completed':
        finish(ProbeResult(False, False, 'fixture'))
    os._exit(17)
"""
        for case, status in (("interrupted", "INTERRUPTED_BLOCKED"),
                             ("completed", "DENIED_RECORDED")):
            r = subprocess.run([sys.executable, "-B", "-c", script, str(self.root), case],
                               timeout=10, check=False)
            self.assertEqual(r.returncode, 17)
            self.assert_blocked(status, case)
            if case == "completed":
                result = DenialStore(self.root).confirm_denial(
                    case, POLICY, ProbeResult(False, False, "fixture"))
                self.assertEqual(result.status, "DENIED_RECORDED")
                self.assertFalse(result.retry_authorized)
                self.assertFalse(result.trading_authorized)
            with self.assertRaises(FileExistsError):
                with DenialStore(self.root).begin(case, POLICY):
                    self.fail("restarted claim")

    def test_final_tamper_symlink_and_hardlink_reject(self):
        with self.store.begin("case", POLICY) as finish:
            finish(ProbeResult(False, False, "fixture"))
        claim = next(self.root.iterdir())
        final = claim / "denied.json"
        original = final.read_bytes()
        final.write_bytes(original.replace(b'"rejected_by_supervisor"', b'"APPROVED"'))
        self.assert_blocked("MISSING_OR_AMBIGUOUS_BLOCKED")
        final.write_bytes(original)
        alias = self.root / "alias"
        os.link(final, alias)
        self.assert_blocked("MISSING_OR_AMBIGUOUS_BLOCKED")
        final.unlink()
        final.symlink_to(alias)
        self.assert_blocked("MISSING_OR_AMBIGUOUS_BLOCKED")

    def test_concurrent_claim_and_closed_writer(self):
        script = """
import sys
from autotrader.pullback_denial import DenialStore
try:
    with DenialStore(sys.argv[1]).begin('case', 'a'*64):
        sys.exit(1)
except FileExistsError:
    sys.exit(0)
"""
        with self.store.begin("case", POLICY) as finish:
            r = subprocess.run([sys.executable, "-B", "-c", script, str(self.root)],
                               timeout=10, check=False)
            self.assertEqual(r.returncode, 0)
        with self.assertRaises(ValueError):
            finish(ProbeResult(False, False, "fixture"))
        self.assert_blocked("INTERRUPTED_BLOCKED")

    def test_insecure_root_denies(self):
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            with self.store.begin("case", POLICY):
                self.fail("insecure root")
        self.assert_blocked("MISSING_OR_AMBIGUOUS_BLOCKED")


class PersistentBoundaryTests(TestCase):
    setUp = supervised_tests.SupervisedBoundaryTests.setUp
    heartbeat = supervised_tests.SupervisedBoundaryTests.heartbeat

    def prepare(self, store):
        cal = timeline()
        case = PersistentDenyOnlyPullbackCase(
            PRIMARY, COSTS, TIMING, cal, journal=self.journal,
            case_id="supervised-fixture", channel=self.channel, denial_store=store)
        with patch("test_pullback_news.NewsGatedPullbackExecutionCase", return_value=case):
            _, _, bar, peak = form(cal)
        r, bar = confirm(case, bar, peak)
        self.assertEqual(r.status, "entry_pending")
        return case, bar

    def attempt(self, case, bar, reason):
        checkpoint = self.journal.snapshot().checkpoint
        r = case.update_quote(quote(CONFIRM + 100, bar.close_x2),
                              account=account(CONFIRM + 100))
        self.assertEqual((r.status, r.reason), ("entry_rejected", reason))
        self.assertTrue(r.sizing.risk.allowed)
        self.assertIsNone(r.position)
        self.assertIsNone(r.trade)
        self.assertFalse(r.trading_authorized)
        self.assertEqual(self.journal.snapshot().checkpoint, checkpoint)
        return r

    def test_actual_boundary_and_recreated_case(self):
        root = self.root / "denials"
        root.mkdir(mode=0o700)
        store = DenialStore(root)
        case, bar = self.prepare(store)
        r = self.attempt(case, bar, "supervisor_deny_only")
        self.assertEqual(store.recover(r.case_id, r.policy_sha256).status, "DENIED_RECORDED")
        recreated, bar = self.prepare(DenialStore(root))
        with patch.object(SupervisorChannel, "check") as probe:
            self.attempt(recreated, bar, "denial_evidence_unavailable")
            probe.assert_not_called()

    def test_begin_failure_before_probe(self):
        case, bar = self.prepare(DenialStore(self.root / "missing"))
        with patch.object(SupervisorChannel, "check") as probe:
            self.attempt(case, bar, "denial_evidence_unavailable")
            probe.assert_not_called()

    def test_final_failure_is_terminal_and_interrupted(self):
        root = self.root / "denials"
        root.mkdir(mode=0o700)
        store = DenialStore(root)
        case, bar = self.prepare(store)
        from autotrader import pullback_denial
        write = pullback_denial._write
        def fail_final(fd, name, record):
            if name == "denied.json":
                raise OSError("fixture write failure")
            return write(fd, name, record)
        with patch.object(pullback_denial, "_write", side_effect=fail_final):
            r = self.attempt(case, bar, "denial_evidence_unavailable")
        self.assertEqual(store.recover(r.case_id, r.policy_sha256).status,
                         "INTERRUPTED_BLOCKED")
