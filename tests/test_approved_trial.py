"""Atomic approved synthetic runs; real ephemeral Ed25519 signatures."""
import hashlib
import json
import multiprocessing
import os
import sqlite3
import subprocess
import tempfile
import unittest
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

from autotrader import approved_trial as approved, signed_trial_review as review
from autotrader import trial_registry as registry, trial_binding as binding, synthetic_trial
from autotrader.candidate_spec import candidates
from autotrader.cost_accounting import RoundTrip
from autotrader.experiment_registry import identity


class ApprovedTrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.keys = {}
        cls.public = {}
        for role in ("proposer", "reviewer"):
            private = Path(tmp.name)/(role+".pem")
            subprocess.run([review.OPENSSL, "genpkey", "-algorithm", "ED25519", "-out", str(private)],
                           check=True, capture_output=True, timeout=5)
            os.chmod(private, 0o600)
            der = subprocess.check_output([review.OPENSSL, "pkey", "-in", str(private), "-pubout", "-outform", "DER"], timeout=5)
            key = hashlib.sha256(der).hexdigest()
            cls.keys[role] = private
            cls.public[role] = (key, {"principal": "test-"+role, "role": role,
                                      "public_der_hex": der.hex()})

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / registry.APPROVED_STORE_NAME
        self.criteria = review.frozen_criteria()
        self.policy = {"schema": review.SCHEMA, "scope": "test-atomic",
                       "criteria_sha256": identity(self.criteria),
                       "keys": deepcopy(dict(self.public.values())), "revoked": []}
        self.trades = (RoundTrip(D("1000"), D("1.1"), D("1.101"), D("0.2"), D("0"), 1),)
        self.spec = self.prepare("one")

    def prepare(self, attempt):
        return approved.prepare_spec(attempt=attempt, candidate=candidates()[1],
                                     start="2017-01-01", end="2017-02-01",
                                     declared_git_revision="a"*40, trades=self.trades)

    def claims(self, action="authorize_run", nonce="a"*32):
        now = review._now()
        return approved.draft_claims(self.db, self.spec, self.policy, self.criteria,
                                     action=action, nonce=nonce,
                                     issued_utc=(now-timedelta(seconds=1)).isoformat(),
                                     expires_utc=(now+timedelta(minutes=5)).isoformat(),
                                     proposer=self.public["proposer"][0], reviewer=self.public["reviewer"][0])

    def sign(self, claims, signer=approved.signing_bytes):
        with tempfile.TemporaryDirectory() as tmp:
            payload = Path(tmp)/"message"
            payload.write_bytes(signer(claims))
            return {"claims": deepcopy(claims), "signatures": {
                role: subprocess.check_output([review.OPENSSL, "pkeyutl", "-sign", "-rawin",
                                                "-inkey", str(key), "-in", str(payload)], timeout=5).hex()
                for role, key in self.keys.items()}}

    def envelope(self, action="authorize_run", nonce="a"*32):
        return self.sign(self.claims(action, nonce))

    def run_approved(self, envelope=None, trades=None):
        return approved.evaluate(self.db, self.spec, self.trades if trades is None else trades,
                                 self.policy, self.criteria, self.envelope() if envelope is None else envelope)

    def state(self):
        return approved.inspect(self.db, self.spec, self.policy, self.criteria)

    def path(self):
        return approved._report_path(self.db, identity(self.spec))

    def pending(self):
        with patch.object(approved, "_report", side_effect=RuntimeError("synthetic crash")), \
             self.assertRaisesRegex(RuntimeError, "crash"):
            self.run_approved()
        self.assertIsNone(self.state()["outcome"])

    def test_approval_and_reservation_committed_before_calculation(self):
        env = self.envelope()
        original = approved._report
        def compute(*args):
            state = self.state()
            self.assertEqual(state["approval_nonce"], env["claims"]["nonce"])
            self.assertIsNone(state["outcome"])
            with sqlite3.connect(self.db) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM runs").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM consumed").fetchone()[0], 1)
            return original(*args)
        with patch.object(approved, "_report", side_effect=compute):
            result = self.run_approved(env)
        self.assertEqual(D(result["outcomes_usd"][0]), D("0.8"))
        self.assertFalse(result["trading_authorized"])
        self.assertEqual(self.state()["outcome"][0], "completed")
        self.assertEqual(approved.verify_completed(self.db, self.spec, self.policy, self.criteria), result)

    def test_forged_or_missing_approval_never_reserves_or_computes(self):
        env = self.envelope()
        env["signatures"]["reviewer"] = "00"*64
        with patch.object(approved, "_report", side_effect=AssertionError("calculated")), \
             self.assertRaisesRegex(ValueError, "signature"):
            self.run_approved(env)
        self.assertFalse(self.db.exists())
        with self.assertRaises(ValueError):
            self.run_approved({})
        self.assertFalse(self.db.exists())

    def test_old_recommendation_signature_cannot_authorize_execution(self):
        env = self.sign(self.claims(), signer=review.signing_bytes)
        with self.assertRaisesRegex(ValueError, "signature"):
            self.run_approved(env)
        self.assertFalse(self.db.exists())

    def test_revoked_signer_or_changed_gate_denied(self):
        env = self.envelope()
        with patch.object(approved, "_gate_sha", return_value="b"*64), \
             self.assertRaisesRegex(ValueError, "claims changed"):
            self.run_approved(env)
        self.policy["revoked"] = [self.public["reviewer"][0]]
        with self.assertRaisesRegex(ValueError, "revoked"):
            self.run_approved(env)
        self.assertFalse(self.db.exists())

    def test_changed_synthetic_inputs_denied_before_admission(self):
        env = self.envelope()
        changed = (RoundTrip(D("2000"), D("1.1"), D("1.101"), D("0.2"), D("0"), 1),)
        with self.assertRaisesRegex(ValueError, "input fingerprint"):
            self.run_approved(env, trades=changed)
        self.assertFalse(self.db.exists())

    def test_legacy_runner_and_direct_registry_cannot_use_dedicated_store(self):
        with self.assertRaisesRegex(ValueError, "dedicated approved store"):
            registry.register_trial(self.db, self.spec)
        with self.assertRaisesRegex(ValueError, "dedicated approved store"):
            binding.evaluate_bound_fixture(self.db, attempt="one", candidate=candidates()[1],
                                           start="2017-01-01", end="2017-02-01",
                                           declared_git_revision="a"*40, trades=self.trades)
        with self.assertRaisesRegex(ValueError, "dedicated approved store"):
            registry.finish_trial(self.db, identity(self.spec), "aborted", "b"*64)
        self.assertFalse(self.db.exists())
        self.run_approved()
        with self.assertRaisesRegex(ValueError, "dedicated approved store"):
            registry.register_trial(self.db, self.prepare("two"))

    def test_store_scope_signature_cannot_be_moved(self):
        env = self.envelope()
        other = self.root/"another"
        other.mkdir()
        self.db = other/registry.APPROVED_STORE_NAME
        with self.assertRaisesRegex(ValueError, "claims changed"):
            self.run_approved(env)
        self.assertFalse(self.db.exists())

    def test_replay_same_approval_never_calculates_twice(self):
        env = self.envelope()
        self.run_approved(env)
        with patch.object(approved, "_report", side_effect=AssertionError("reran")), \
             self.assertRaisesRegex(ValueError, "already consumed"):
            self.run_approved(env)

    def test_nonce_reuse_different_attempt_rolls_back_reservation(self):
        self.run_approved()
        self.spec = self.prepare("two")
        env = self.envelope()
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_approved(env)
        self.assertIsNone(self.state())
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM runs").fetchone()[0], 1)

    def test_atomic_reservation_rollback_on_consume_failure(self):
        self.run_approved()
        self.spec = self.prepare("two")
        env = self.envelope(nonce="b"*32)
        with patch.object(approved, "_consume", side_effect=OSError("injected write failure")), \
             self.assertRaises(OSError):
            self.run_approved(env)
        self.assertIsNone(self.state())
        self.run_approved(env)
        self.assertEqual(self.state()["outcome"][0], "completed")

    def test_real_child_process_death_after_consumption_releases_lock_no_rerun(self):
        env = self.envelope()
        def child():
            with patch.object(approved, "_report", side_effect=lambda *args: os._exit(73)):
                self.run_approved(env)
        proc = multiprocessing.get_context("fork").Process(target=child)
        proc.start()
        try:
            proc.join(10)
            self.assertEqual(proc.exitcode, 73)
        finally:
            if proc.is_alive():
                proc.kill()
                proc.join(5)
            proc.close()
        self.assertIsNone(self.state()["outcome"])
        with self.assertRaisesRegex(ValueError, "already consumed"):
            self.run_approved(env)
        new = self.envelope("abort_without_publication", "b"*32)
        approved.abort_pending(self.db, self.spec, self.policy, self.criteria, new)
        self.assertEqual(self.state()["outcome"][0], "aborted")

    def test_active_execution_lock_blocks_recovery_and_execution(self):
        self.pending()
        env = self.envelope("abort_without_publication", "b"*32)
        with approved._execution_lock(self.db):
            with self.assertRaises(BlockingIOError):
                approved.abort_pending(self.db, self.spec, self.policy, self.criteria, env)
            with self.assertRaises(BlockingIOError):
                self.run_approved(env)
        self.assertIsNone(self.state()["outcome"])
        self.assertTrue((self.root/(self.db.name+".execution.flock")).exists())

    def test_abort_consumes_new_signature_and_preserves_no_report(self):
        self.pending()
        env = self.envelope("abort_without_publication", "b"*32)
        evidence = approved.abort_pending(self.db, self.spec, self.policy, self.criteria, env)
        self.assertEqual(self.state()["outcome"][:2], ["aborted", evidence])
        self.assertEqual(approved.verify_aborted(self.db, self.spec, self.policy, self.criteria), self.state())
        self.assertFalse(self.path().exists())
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM consumed").fetchone()[0], 2)
        with self.assertRaisesRegex(ValueError, "exact pending"):
            approved.abort_pending(self.db, self.spec, self.policy, self.criteria, env)

    def test_aborted_verification_rejects_later_artifact_or_tampered_recovery(self):
        self.pending()
        env = self.envelope("abort_without_publication", "b"*32)
        approved.abort_pending(self.db, self.spec, self.policy, self.criteria, env)
        self.assertEqual(approved.verify_aborted(self.db, self.spec, self.policy, self.criteria), self.state())
        artifact = self.path()
        artifact.write_text("unexpected synthetic artifact")
        with self.assertRaises(FileExistsError):
            approved.verify_aborted(self.db, self.spec, self.policy, self.criteria)
        artifact.unlink()
        trigger = dict(approved.TRIGGERS)["consumed_no_update"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("DROP TRIGGER consumed_no_update")
            conn.execute("UPDATE consumed SET record='{}' WHERE action='abort_without_publication'")
            conn.execute(trigger)
        with self.assertRaises(ValueError):
            approved.verify_aborted(self.db, self.spec, self.policy, self.criteria)

    def test_recovery_nonce_collision_rolls_back_abandonment(self):
        self.pending()
        env = self.envelope("abort_without_publication", "a"*32)
        with self.assertRaises(sqlite3.IntegrityError):
            approved.abort_pending(self.db, self.spec, self.policy, self.criteria, env)
        self.assertIsNone(self.state()["outcome"])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM consumed").fetchone()[0], 1)

    def test_report_appearing_after_recovery_signing_blocks_abort(self):
        self.pending()
        env = self.envelope("abort_without_publication", "b"*32)
        self.path().write_text("ambiguous synthetic artifact")
        with self.assertRaises(FileExistsError):
            approved.abort_pending(self.db, self.spec, self.policy, self.criteria, env)
        self.assertIsNone(self.state()["outcome"])
        self.assertEqual(self.path().read_text(), "ambiguous synthetic artifact")

    def test_post_publication_crash_leaves_report_and_pending_no_abort(self):
        with patch.object(approved, "_complete", side_effect=OSError("post publication")), \
             self.assertRaises(OSError):
            self.run_approved()
        self.assertIsNone(self.state()["outcome"])
        self.assertTrue(self.path().is_file())
        with self.assertRaises(FileExistsError):
            self.envelope("abort_without_publication", "b"*32)

    def test_partial_staging_publication_is_preserved_and_blocks_abort(self):
        with patch.object(approved.os, "link", side_effect=OSError("link failed")), \
             self.assertRaises(OSError):
            self.run_approved()
        stage = approved._stage_path(self.db, identity(self.spec))
        self.assertTrue(stage.is_file())
        self.assertFalse(self.path().exists())
        self.assertIsNone(self.state()["outcome"])
        with self.assertRaises(FileExistsError):
            self.envelope("abort_without_publication", "b"*32)
        self.assertTrue(stage.is_file())

    def test_initial_directory_sync_failure_never_computes(self):
        env = self.envelope()
        with patch.object(approved, "_sync_directory", side_effect=OSError("sync failed")), \
             patch.object(approved, "_report", side_effect=AssertionError("computed")), \
             self.assertRaises(OSError):
            self.run_approved(env)
        self.assertIsNone(self.state()["outcome"])
        with self.assertRaisesRegex(ValueError, "already consumed"):
            self.run_approved(env)

    def test_recovery_failure_after_consumption_rolls_back_both_records(self):
        self.pending()
        env = self.envelope("abort_without_publication", "b"*32)
        actual = approved._consume
        def fail_after_insert(*args):
            actual(*args)
            raise OSError("crash before terminal")
        with patch.object(approved, "_consume", side_effect=fail_after_insert), \
             self.assertRaises(OSError):
            approved.abort_pending(self.db, self.spec, self.policy, self.criteria, env)
        self.assertIsNone(self.state()["outcome"])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM consumed").fetchone()[0], 1)
        approved.abort_pending(self.db, self.spec, self.policy, self.criteria, env)
        self.assertEqual(self.state()["outcome"][0], "aborted")

    def test_signed_abort_cannot_be_passed_to_execution(self):
        self.pending()
        env = self.envelope("abort_without_publication", "b"*32)
        with self.assertRaisesRegex(ValueError, "wrong signed"):
            self.run_approved(env)
        self.assertIsNone(self.state()["outcome"])

    def test_report_byte_mutation_fails_completed_verification(self):
        self.run_approved()
        self.path().write_bytes(self.path().read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "byte hash"):
            approved.verify_completed(self.db, self.spec, self.policy, self.criteria)

    def test_consumed_evidence_tamper_fails_completed_verification(self):
        self.run_approved()
        trigger = dict(approved.TRIGGERS)["consumed_no_update"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("DROP TRIGGER consumed_no_update")
            conn.execute("UPDATE consumed SET record='{}'")
            conn.execute(trigger)
        with self.assertRaises(ValueError):
            approved.verify_completed(self.db, self.spec, self.policy, self.criteria)

    def test_existing_empty_foreign_store_not_initialized(self):
        env = self.envelope()
        self.db.touch()
        with self.assertRaisesRegex(ValueError, "schema mismatch"):
            self.run_approved(env)
        self.assertEqual(self.db.stat().st_size, 0)

    def test_lock_alias_rejected_before_store_creation(self):
        env = self.envelope()
        fake = self.root/"fake"
        fake.write_text("fixture")
        (self.root/(self.db.name+".execution.flock")).symlink_to(fake)
        with self.assertRaisesRegex(ValueError, "alias"):
            self.run_approved(env)
        self.assertFalse(self.db.exists())

    def test_append_only_replacement_and_delete_denied(self):
        self.run_approved()
        with sqlite3.connect(self.db) as conn:
            for table in ("runs", "consumed", "terminal"):
                for sql in (f"DELETE FROM {table}", f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}"):
                    with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                        conn.execute(sql)

    def test_restricted_metadata_denies_before_receipt_payload(self):
        self.run_approved()
        trigger = dict(approved.TRIGGERS)["runs_no_update"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("DROP TRIGGER runs_no_update")
            conn.execute("UPDATE runs SET start='2025-01-01',end='2025-02-01'")
            conn.execute(trigger)
        with patch.object(registry, "_checked_row", side_effect=AssertionError("payload accessed")), \
             self.assertRaisesRegex(ValueError, "outside development"):
            self.state()
