"""Generated-only one-shot execution, durable terminal outcomes and restart."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from autotrader import pullback_runtime as runtime
from autotrader.pullback_loss_journal import LossJournal
from autotrader.pullback_news import NewsGatedPullbackExecutionCase
from autotrader.pullback_research_protocol import PRIMARY, SCENARIOS, SCENES, KEY
from autotrader.pullback_research_tapes import generate
from autotrader.supervisor_channel import ProbeResult, SupervisorChannel

PROBE = ProbeResult(True, True, "persistent_halt")


class RuntimeTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "runtime"
        self.root.mkdir(mode=0o700)
        tape = generate(SCENES[0], SCENARIOS[0])
        cfg = SCENARIOS[0]
        scope = NewsGatedPullbackExecutionCase(
            PRIMARY, cfg.costs, cfg.timing, tape.timeline).report().policy_sha256
        self.journal = LossJournal(
            self.base / "pullback-loss-fixture", journal_id="runtime-fixture",
            scope_sha256=scope, mode="two_loss_latch", reset_key=KEY,
            now_ms=tape.events[0].available_ms)
        self.addCleanup(self.journal.close)
        # Explicit fake diagnostic in these storage tests; real socket tests
        # remain in test_pullback_supervised and test_supervisor_channel.
        self.channel = object.__new__(SupervisorChannel)
        self.checkpoint = self.journal.snapshot().checkpoint

    def provision(self, scene=0):
        return runtime.provision(self.root, scene=scene, scenario=0, journal=self.journal)

    def run_case(self, digest):
        r = runtime.run(self.root, expected_plan_sha256=digest, journal=self.journal,
                        channel=self.channel)
        self.assertFalse(r.trading_authorized)
        self.assertFalse(r.retry_authorized)
        self.assertEqual(self.journal.snapshot().checkpoint, self.checkpoint)
        self.assertIsNone(self.journal.snapshot().active_case_id)
        return r

    def recovery(self, digest):
        r = runtime.recover(self.root, expected_plan_sha256=digest)
        self.assertFalse(r.trading_authorized)
        self.assertFalse(r.retry_authorized)
        return r

    def terminal(self):
        return json.loads((self.root / "attempt" / "terminal.json").read_bytes())["payload"]

    def test_supervisor_denial_and_recreated_runtime_no_second_probe(self):
        digest = self.provision()
        with patch.object(SupervisorChannel, "check", return_value=PROBE) as probe:
            r = self.run_case(digest)
            self.assertEqual(r.status, "rejected_by_supervisor")
            self.assertEqual(self.recovery(digest), r)
            with self.assertRaises(ValueError):
                self.run_case(digest)
            probe.assert_called_once()
        self.assertEqual(self.terminal()["order_state"], "no_order_created")
        self.assertTrue(self.terminal()["risk_allowed"])

    def test_early_news_rejection_is_durable(self):
        digest = self.provision(scene=4)
        with patch.object(SupervisorChannel, "check") as probe:
            r = self.run_case(digest)
            probe.assert_not_called()
        self.assertEqual(r.status, "rejected_before_supervisor")
        self.assertTrue(r.reason.startswith("news_"))
        self.assertEqual(self.recovery(digest), r)
        self.assertIsNone(self.terminal()["probe"])

    def test_early_risk_rejection_is_durable(self):
        digest = self.provision()
        from dataclasses import replace
        account = runtime._account
        def poor(now):
            return replace(account(now), reconciled=False)
        with patch.object(runtime, "_account", side_effect=poor),                 patch.object(SupervisorChannel, "check") as probe:
            r = self.run_case(digest)
            probe.assert_not_called()
        self.assertEqual(r.status, "rejected_before_supervisor")
        self.assertFalse(self.terminal()["risk_allowed"])
        self.assertEqual(self.recovery(digest), r)

    def test_claim_before_generation_and_no_resume_after_failure(self):
        digest = self.provision()
        def fail(*args):
            self.assertTrue((self.root / "attempt" / "begin.json").is_file())
            raise OSError("fixture")
        with patch.object(runtime, "generate", side_effect=fail),                 patch.object(SupervisorChannel, "check") as probe:
            with self.assertRaises(OSError):
                self.run_case(digest)
            probe.assert_not_called()
        self.assertEqual(self.recovery(digest).status, "interrupted_blocked")
        with self.assertRaises(ValueError):
            self.run_case(digest)

    def test_plan_copy_and_wrong_digest_block_before_attempt(self):
        digest = self.provision()
        with self.assertRaises(ValueError):
            self.run_case("b"*64)
        self.assertFalse((self.root / "attempt").exists())
        copy = self.base / "other"
        copy.mkdir(mode=0o700)
        (copy / "plan.json").write_bytes((self.root / "plan.json").read_bytes())
        (copy / "plan.json").chmod(0o600)
        with self.assertRaises(ValueError):
            runtime.run(copy, expected_plan_sha256=digest, journal=self.journal,
                        channel=self.channel)
        self.assertFalse((copy / "attempt").exists())

    def test_terminal_failure_leaves_claim_and_blocks_repeat(self):
        digest = self.provision()
        write = runtime._write
        def fail_final(fd, name, record):
            if name == "terminal.json":
                raise OSError("fixture")
            return write(fd, name, record)
        with patch.object(runtime, "_write", side_effect=fail_final),                 patch.object(SupervisorChannel, "check", return_value=PROBE) as probe:
            with self.assertRaises(OSError):
                self.run_case(digest)
            with self.assertRaises(ValueError):
                self.run_case(digest)
            probe.assert_called_once()
        self.assertEqual(self.recovery(digest).status, "interrupted_blocked")

    def test_terminal_probe_mismatch_blocked(self):
        digest = self.provision()
        with patch.object(SupervisorChannel, "check", return_value=PROBE):
            self.run_case(digest)
        target = self.root / "attempt" / "terminal.json"
        record = self.terminal()
        record["probe"]["reason"] = "altered"
        target.write_bytes(runtime._encode({"payload": record, "sha256": runtime._sha(record)}))
        self.assertEqual(self.recovery(digest).status, "missing_or_ambiguous_blocked")

    def test_empty_claim_and_changed_plan_are_not_reusable(self):
        digest = self.provision()
        (self.root / "attempt").mkdir(mode=0o700)
        self.assertEqual(self.recovery(digest).status, "missing_or_ambiguous_blocked")
        with self.assertRaises(ValueError):
            self.run_case(digest)
        with self.assertRaises(ValueError):
            self.provision()

    def test_changed_loss_checkpoint_blocks_before_attempt(self):
        digest = self.provision()
        snapshot = self.journal.snapshot()
        self.journal.close()
        opened = LossJournal(self.base / "pullback-loss-fixture",
                             journal_id=snapshot.journal_id,
                             scope_sha256=snapshot.scope_sha256, mode=snapshot.mode,
                             reset_key=KEY, now_ms=snapshot.last_ms,
                             recover=True, expected_checkpoint=snapshot.checkpoint)
        self.addCleanup(opened.close)
        self.assertNotEqual(opened.snapshot().checkpoint, snapshot.checkpoint)
        with patch.object(SupervisorChannel, "check") as probe:
            with self.assertRaises(ValueError):
                runtime.run(self.root, expected_plan_sha256=digest, journal=opened,
                            channel=self.channel)
            probe.assert_not_called()
        self.assertFalse((self.root / "attempt").exists())

    def test_concurrent_start_excludes_second_before_generation(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        digest = self.provision()
        entered, release = Event(), Event()
        generate_real = runtime.generate
        def paused(*args):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("fixture")
            return generate_real(*args)
        with patch.object(runtime, "generate", side_effect=paused) as gen, \
                patch.object(SupervisorChannel, "check", return_value=PROBE) as probe:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(self.run_case, digest)
                try:
                    self.assertTrue(entered.wait(5))
                    with self.assertRaises(ValueError):
                        self.run_case(digest)
                finally:
                    release.set()
                self.assertEqual(future.result(timeout=10).status, "rejected_by_supervisor")
            gen.assert_called_once()
            probe.assert_called_once()

    def test_real_supervisor_child_denies(self):
        from dataclasses import asdict
        from autotrader.supervisor_health import Heartbeat
        from autotrader.supervisor_runtime import publish, read_clock
        root = self.base / "supervisor"
        root.mkdir(mode=0o700)
        digest = self.provision()
        now = read_clock()
        publish(root / "worker.json", asdict(
            Heartbeat(now, 1, now.monotonic_ms, now.utc_ms)))
        with SupervisorChannel.launch(root) as self.channel:
            r = self.run_case(digest)
        self.assertEqual(r.status, "rejected_by_supervisor")
        self.assertTrue(self.terminal()["probe"]["reachable"])
        self.assertTrue(self.terminal()["probe"]["healthy"])
        self.assertEqual(self.recovery(digest), r)

    def test_abrupt_process_exit_preserves_claim(self):
        import subprocess
        import sys
        script = """
import os, sys
from pathlib import Path
from unittest.mock import patch
from autotrader import pullback_runtime as r
from autotrader.pullback_loss_journal import LossJournal
from autotrader.pullback_news import NewsGatedPullbackExecutionCase
from autotrader.pullback_research_protocol import PRIMARY, SCENARIOS, SCENES, KEY
from autotrader.pullback_research_tapes import generate
from autotrader.supervisor_channel import SupervisorChannel, ProbeResult
base = Path(sys.argv[1])
root = base / "runtime"
root.mkdir(mode=0o700)
cfg = SCENARIOS[0]
tape = generate(SCENES[0], cfg)
scope = NewsGatedPullbackExecutionCase(PRIMARY, cfg.costs, cfg.timing,
                                      tape.timeline).report().policy_sha256
with LossJournal(base / "pullback-loss-fixture", journal_id="child-fixture",
                 scope_sha256=scope, mode="two_loss_latch", reset_key=KEY,
                 now_ms=tape.events[0].available_ms) as journal:
    digest = r.provision(root, scene=0, scenario=0, journal=journal)
    print(digest, flush=True)
    channel = object.__new__(SupervisorChannel)
    if sys.argv[2] == "interrupted":
        with patch.object(r, "generate", side_effect=lambda *a: os._exit(19)):
            r.run(root, expected_plan_sha256=digest, journal=journal, channel=channel)
    else:
        with patch.object(SupervisorChannel, "check",
                          return_value=ProbeResult(True, True, "persistent_halt")):
            r.run(root, expected_plan_sha256=digest, journal=journal, channel=channel)
        os._exit(19)
"""
        for label, expected_status in (("interrupted", "interrupted_blocked"),
                                       ("completed", "rejected_by_supervisor")):
            base = self.base / label
            base.mkdir(mode=0o700)
            p = subprocess.run([sys.executable, "-B", "-c", script, str(base), label],
                               capture_output=True, text=True, timeout=10)
            self.assertEqual(p.returncode, 19, p.stderr)
            digest = p.stdout.strip()
            result = runtime.recover(base / "runtime", expected_plan_sha256=digest)
            self.assertEqual(result.status, expected_status)
            self.assertFalse(result.retry_authorized)
            self.assertFalse(result.trading_authorized)

    def test_identical_snapshot_in_distinct_journal_is_rejected(self):
        digest = self.provision()
        original = self.journal.snapshot()
        other = self.base / "other"
        other.mkdir(mode=0o700)
        substitute = LossJournal(other / "pullback-loss-fixture",
                                 journal_id=original.journal_id,
                                 scope_sha256=original.scope_sha256, mode=original.mode,
                                 reset_key=KEY, now_ms=original.last_ms)
        self.addCleanup(substitute.close)
        self.assertEqual(substitute.snapshot(), original)
        self.assertNotEqual(substitute.storage_identity(), self.journal.storage_identity())
        with patch.object(SupervisorChannel, "check", return_value=PROBE) as probe:
            with self.assertRaisesRegex(ValueError, "storage identity changed"):
                runtime.run(self.root, expected_plan_sha256=digest, journal=substitute,
                            channel=self.channel)
            probe.assert_not_called()
            self.assertFalse((self.root / "attempt").exists())
            self.assertEqual(self.run_case(digest).status, "rejected_by_supervisor")
            probe.assert_called_once()
        self.assertEqual(self.journal.snapshot(), original)
        self.assertEqual(substitute.snapshot(), original)

    def test_open_journal_path_replacement_is_rejected(self):
        import shutil
        digest = self.provision()
        path = self.base / "pullback-loss-fixture"
        relocated = self.base / "old-journal"
        path.rename(relocated)
        shutil.copytree(relocated, path)
        path.chmod(0o700)
        # The object still reports the old cached snapshot.
        self.assertEqual(self.journal.snapshot().checkpoint, self.checkpoint)
        with patch.object(SupervisorChannel, "check") as probe:
            with self.assertRaisesRegex(ValueError, "directory or held owner lock changed"):
                self.run_case(digest)
            probe.assert_not_called()
        self.assertFalse((self.root / "attempt").exists())

    def test_replaced_owner_lock_is_rejected(self):
        import os
        digest = self.provision()
        path = self.base / "pullback-loss-fixture" / "owner.lock"
        path.rename(path.with_name("owner.old"))
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        with patch.object(SupervisorChannel, "check") as probe:
            with self.assertRaisesRegex(ValueError, "directory or held owner lock changed"):
                self.run_case(digest)
            probe.assert_not_called()
        self.assertFalse((self.root / "attempt").exists())

    def test_journal_replacement_after_claim_blocks_before_evaluation(self):
        digest = self.provision()
        generate_real = runtime.generate
        def replace_lock(*args):
            tape = generate_real(*args)
            path = self.base / "pullback-loss-fixture" / "owner.lock"
            path.unlink()
            path.touch(mode=0o600)
            return tape
        with patch.object(runtime, "generate", side_effect=replace_lock), \
                patch.object(SupervisorChannel, "check") as probe:
            with self.assertRaisesRegex(ValueError, "directory or held owner lock changed"):
                self.run_case(digest)
            probe.assert_not_called()
        self.assertEqual(self.recovery(digest).status, "interrupted_blocked")
        with self.assertRaises(ValueError):
            self.run_case(digest)

    def test_legacy_plan_without_storage_binding_fails_closed(self):
        self.provision()
        target = self.root / "plan.json"
        plan = json.loads(target.read_bytes())
        del plan["loss_storage"]
        plan["protocol"] = "pullback_one_shot_runtime_v1"
        target.write_bytes(runtime._encode(plan))
        digest = runtime._sha(plan)
        with patch.object(SupervisorChannel, "check") as probe:
            with self.assertRaises(ValueError):
                self.run_case(digest)
            probe.assert_not_called()
        self.assertEqual(self.recovery(digest).status, "missing_or_ambiguous_blocked")
        self.assertFalse((self.root / "attempt").exists())

    def _assert_changed_journal_blocks(self, mutation):
        digest = self.provision()
        path = self.base / "pullback-loss-fixture"
        mutation(path)
        # Confirm the cached snapshot alone cannot detect this mutation.
        self.assertEqual(self.journal.snapshot().checkpoint, self.checkpoint)
        with patch.object(SupervisorChannel, "check", return_value=PROBE) as probe:
            with self.assertRaises(ValueError):
                self.run_case(digest)
            probe.assert_not_called()
        self.assertFalse((self.root / "attempt").exists())
        self.assertEqual(self.recovery(digest).status, "missing_or_ambiguous_blocked")
        with self.assertRaises(ValueError):
            self.journal.snapshot()  # verified replay permanently faulted the open journal

    def test_corrupt_record_after_provision_blocks_before_probe(self):
        def corrupt(path):
            record = path / "00000001.json"
            row = json.loads(record.read_bytes())
            row["sha256"] = "0" * 64
            record.write_bytes(runtime._encode(row))
        self._assert_changed_journal_blocks(corrupt)

    def test_deleted_record_after_provision_blocks_before_probe(self):
        self._assert_changed_journal_blocks(lambda path: (path / "00000001.json").unlink())

    def test_added_record_after_provision_blocks_before_probe(self):
        def add(path):
            (path / "00000002.json").write_bytes(b"{}")
        self._assert_changed_journal_blocks(add)

    def test_record_change_after_claim_blocks_before_evaluation(self):
        digest = self.provision()
        generate_real = runtime.generate
        def corrupt(*args):
            tape = generate_real(*args)
            record = self.base / "pullback-loss-fixture" / "00000001.json"
            record.write_bytes(b"{}")
            return tape
        with patch.object(runtime, "generate", side_effect=corrupt), \
                patch.object(SupervisorChannel, "check", return_value=PROBE) as probe:
            with self.assertRaises(ValueError):
                self.run_case(digest)
            probe.assert_not_called()
        self.assertEqual(self.recovery(digest).status, "interrupted_blocked")
        with self.assertRaises(ValueError):
            self.run_case(digest)
