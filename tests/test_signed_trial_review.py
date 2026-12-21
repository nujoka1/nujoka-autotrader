"""Ephemeral Ed25519 keys and invented content-bound synthetic trial receipts."""
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from autotrader import signed_trial_review as review, trial_registry as registry, trial_binding
from autotrader.candidate_spec import candidates, candidate_id
from autotrader.experiment_registry import identity
from dataclasses import asdict


class SignedTrialReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys_dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.keys_dir.cleanup)
        cls.signing_keys = {}
        cls.public_keys = {}
        for role in ("proposer", "reviewer"):
            private = Path(cls.keys_dir.name) / (role + ".pem")
            subprocess.run([review.OPENSSL, "genpkey", "-algorithm", "ED25519", "-out", str(private)],
                           check=True, capture_output=True, timeout=5)
            os.chmod(private, 0o600)
            der = subprocess.check_output([review.OPENSSL, "pkey", "-in", str(private), "-pubout",
                                           "-outform", "DER"], timeout=5)
            cls.signing_keys[role] = private
            key_id = hashlib.sha256(der).hexdigest()
            cls.public_keys[role] = (key_id, {"principal": "test-" + role, "role": role,
                                              "public_der_hex": der.hex()})

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "trials.sqlite"
        self.ledger = review._ledger(self.db)
        self.criteria = review.frozen_criteria()
        self.policy = {"schema": review.SCHEMA, "scope": "test-engineering",
                       "criteria_sha256": identity(self.criteria),
                       "keys": dict(self.public_keys.values()), "revoked": []}
        self.policy = deepcopy(self.policy)
        self.proposer = self.public_keys["proposer"][0]
        self.reviewer = self.public_keys["reviewer"][0]
        self.now = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
        clock = patch.object(review, "_now", return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)
        c = candidates()[0]
        config = asdict(c)
        implementation = trial_binding._implementation("a"*40)
        self.spec = registry.validate_spec({
            "attempt": "one", "candidate": candidate_id(c), "hypothesis": c.hypothesis,
            "start": "2017-01-01", "end": "2017-02-01",
            "config_sha256": identity(config), "protocol_sha256": identity(trial_binding.PROTOCOL),
            "implementation_sha256": identity(implementation),
            "binding": {"schema": trial_binding.SCHEMA, "configuration": config,
                        "protocol": trial_binding.PROTOCOL, "implementation": implementation,
                        "input": {"sha256": identity([]), "count": 0}}})

    def claims(self, **kwargs):
        common = dict(action="preregister", nonce="a"*32,
                      issued_utc=(self.now-timedelta(minutes=1)).isoformat(),
                      expires_utc=(self.now+timedelta(minutes=5)).isoformat(),
                      proposer=self.proposer, reviewer=self.reviewer)
        return review.draft_claims(self.db, self.spec, self.policy, self.criteria,
                                   **{**common, **kwargs})

    def sign(self, claims):
        # Test-only signing keys never enter the verification module/ledger.
        with tempfile.TemporaryDirectory() as tmp:
            payload = Path(tmp) / "claims.bin"
            payload.write_bytes(review.signing_bytes(claims))
            return {"claims": deepcopy(claims), "signatures": {
                role: subprocess.check_output([review.OPENSSL, "pkeyutl", "-sign", "-rawin",
                                                "-inkey", str(key), "-in", str(payload)],
                                               timeout=5).hex()
                for role, key in self.signing_keys.items()}}

    def record(self, envelope):
        return review.record_review(self.db, self.spec, self.policy, self.criteria, envelope)

    def test_valid_dual_signatures_record_review_without_trial_creation(self):
        envelope = self.sign(self.claims())
        self.assertFalse(self.db.exists())
        key = self.record(envelope)
        self.assertFalse(self.db.exists())
        self.assertEqual(self.ledger.stat().st_mode & 0o077, 0)
        self.assertEqual(review.list_reviews(self.db, self.policy, self.criteria)[0]["review"], key)
        audited = review.audit_review(self.db, key, self.policy, self.criteria)
        self.assertTrue(audited["historical_signatures_verified"])
        self.assertFalse(audited["execution_authorized"])
        self.assertFalse(audited["trial_outcome_changed"])
        self.assertEqual(audited["record"]["receipt"], self.spec)
        self.assertNotIn("PRIVATE KEY", json.dumps(audited))

    def test_forged_or_missing_signature_rejected_without_ledger(self):
        for role in ("proposer", "reviewer"):
            env = self.sign(self.claims())
            env["signatures"][role] = "00"*64
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "signature"):
                self.record(env)
            self.assertFalse(self.ledger.exists())
        env = self.sign(self.claims())
        del env["signatures"]["reviewer"]
        with self.assertRaises(ValueError):
            self.record(env)
        self.assertFalse(self.ledger.exists())

    def test_tampered_claims_signed_or_unsigned_are_denied(self):
        for field, value in (("trial", "d"*64), ("disposition", "mark_completed"),
                             ("synthetic_only", False), ("criteria_sha256", "e"*64)):
            with self.subTest(field=field):
                claims = self.claims()
                claims[field] = value
                with self.assertRaisesRegex(ValueError, "claims"):
                    self.record(self.sign(claims))
        self.assertFalse(self.ledger.exists())

    def test_receipt_change_denied_even_for_matching_attempt(self):
        env = self.sign(self.claims())
        self.spec["end"] = "2017-03-01"
        with self.assertRaisesRegex(ValueError, "claims"):
            self.record(env)

    def test_wrong_role_same_key_and_duplicate_principal_denied(self):
        for kwargs in (dict(proposer=self.reviewer, reviewer=self.proposer),
                       dict(proposer=self.proposer, reviewer=self.proposer)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.claims(**kwargs)
        self.policy["keys"][self.reviewer]["principal"] = "test-proposer"
        with self.assertRaisesRegex(ValueError, "duplicate principal"):
            self.claims()

    def test_revoked_key_denies_previously_valid_signature(self):
        env = self.sign(self.claims())
        self.policy["revoked"] = [self.reviewer]
        with self.assertRaisesRegex(ValueError, "revoked"):
            self.record(env)
        self.assertFalse(self.ledger.exists())

    def test_policy_change_invalidates_previously_signed_claims(self):
        env = self.sign(self.claims())
        self.policy["scope"] = "test-other"
        with self.assertRaisesRegex(ValueError, "claims"):
            self.record(env)

    def test_threshold_or_criteria_change_is_not_accepted(self):
        env = self.sign(self.claims())
        self.criteria["trading_authorized"] = True
        self.policy["criteria_sha256"] = identity(self.criteria)
        with self.assertRaisesRegex(ValueError, "criteria changed"):
            self.record(env)

    def test_future_expired_and_overlong_review_denied(self):
        for changes in (
            {"issued_utc": (self.now+timedelta(seconds=1)).isoformat()},
            {"expires_utc": self.now.isoformat()},
            {"expires_utc": (self.now+timedelta(days=2)).isoformat()},
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "expired"):
                self.claims(**changes)

    def test_expiry_is_checked_at_consumption(self):
        env = self.sign(self.claims())
        with patch.object(review, "_now", return_value=self.now+timedelta(hours=1)), \
             self.assertRaisesRegex(ValueError, "expired"):
            self.record(env)

    def test_store_binding_rejects_copy_to_different_path(self):
        env = self.sign(self.claims())
        other = self.root / "other.sqlite"
        with self.assertRaisesRegex(ValueError, "claims"):
            review.record_review(other, self.spec, self.policy, self.criteria, env)

    def test_nonce_and_attempt_replay_rejected_in_durable_store(self):
        envelope = self.sign(self.claims())
        self.record(envelope)
        with self.assertRaises(sqlite3.IntegrityError):
            self.record(envelope)
        with self.assertRaises(sqlite3.IntegrityError):
            self.record(self.sign(self.claims(nonce="b"*32)))
        self.spec["attempt"] = "two"
        with self.assertRaises(sqlite3.IntegrityError):
            self.record(self.sign(self.claims()))
        self.assertEqual(len(review.list_reviews(self.db, self.policy, self.criteria)), 1)

    def test_concurrent_consumption_only_one_record(self):
        self.record(self.sign(self.claims()))
        self.spec["attempt"] = "two"
        env = self.sign(self.claims(nonce="b"*32))
        def attempt(_):
            try:
                return self.record(env)
            except sqlite3.IntegrityError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, range(2)))
        self.assertEqual(sum(x is not None for x in results), 1)

    def test_snapshot_and_expiry_rechecked_after_review_write_lock(self):
        self.record(self.sign(self.claims()))
        self.spec["attempt"] = "two"
        env = self.sign(self.claims(nonce="b"*32))
        with patch.object(review, "_snapshot", side_effect=[None, "changed"]), \
             self.assertRaisesRegex(ValueError, "state changed"):
            self.record(env)
        with patch.object(review, "_now", side_effect=[self.now, self.now+timedelta(hours=1)]), \
             self.assertRaisesRegex(ValueError, "expired"):
            self.record(env)
        self.assertEqual(len(review.list_reviews(self.db, self.policy, self.criteria)), 1)

    def test_unbound_or_restricted_receipt_denied_before_snapshot(self):
        with patch.object(registry, "inspect_attempt", side_effect=AssertionError("inspected")):
            invalid = self.spec.pop("binding")
            with self.assertRaisesRegex(ValueError, "content-bound"):
                self.claims()
            self.spec["binding"] = invalid
            self.spec["end"] = "2025-02-01"
            with self.assertRaisesRegex(ValueError, "outside development"):
                self.claims()

    def test_no_retrospective_preregistration(self):
        env = self.sign(self.claims())
        registry.register_trial(self.db, self.spec)
        with self.assertRaisesRegex(ValueError, "already registered"):
            self.record(env)
        self.assertFalse(self.ledger.exists())

    def test_pending_recommendation_never_changes_trial_or_artifact(self):
        trial = registry.register_trial(self.db, self.spec)
        path = trial_binding._report_path(self.db, trial)
        path.write_text("preserved synthetic interrupted artifact")
        before = path.read_bytes()
        envelope = self.sign(self.claims(action="review_pending"))
        key = self.record(envelope)
        self.assertIsNone(registry.read_trial(self.db, trial)[1])
        self.assertEqual(path.read_bytes(), before)
        audited = review.audit_review(self.db, key, self.policy, self.criteria)
        self.assertFalse(audited["trial_outcome_changed"])
        self.assertEqual(audited["record"]["envelope"]["claims"]["disposition"],
                         "recommend_abandon_without_rerun")

    def test_pending_review_denied_if_outcome_appears_before_consumption(self):
        trial = registry.register_trial(self.db, self.spec)
        env = self.sign(self.claims(action="review_pending"))
        registry.finish_trial(self.db, trial, "aborted", "d"*64)
        with self.assertRaisesRegex(ValueError, "exact pending"):
            self.record(env)
        self.assertFalse(self.ledger.exists())

    def test_append_only_review_guards(self):
        self.record(self.sign(self.claims()))
        with sqlite3.connect(self.ledger) as conn:
            for statement in ("UPDATE reviews SET action='review_pending'", "DELETE FROM reviews",
                              "INSERT OR REPLACE INTO reviews SELECT * FROM reviews"):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(statement)

    def test_ledger_alias_fails_without_opening_target(self):
        target = self.root / "other"
        target.write_text("synthetic")
        self.ledger.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "alias"):
            self.record(self.sign(self.claims()))
        self.assertEqual(target.read_text(), "synthetic")

    def test_record_tampering_detected_before_signature_check(self):
        key = self.record(self.sign(self.claims()))
        trigger = dict(review.TRIGGERS)["review_no_update"]
        with sqlite3.connect(self.ledger) as conn:
            conn.execute("DROP TRIGGER review_no_update")
            conn.execute("UPDATE reviews SET record='{}'")
            conn.execute(trigger)
        with self.assertRaises(ValueError):
            review.audit_review(self.db, key, self.policy, self.criteria)

    def test_mixed_date_metadata_denied_before_record_decode(self):
        key = self.record(self.sign(self.claims()))
        trigger = dict(review.TRIGGERS)["review_no_update"]
        with sqlite3.connect(self.ledger) as conn:
            conn.execute("DROP TRIGGER review_no_update")
            conn.execute("UPDATE reviews SET start='2025-01-01',end='2025-02-01'")
            conn.execute(trigger)
        # list_reviews retrieves no record payload.
        with self.assertRaisesRegex(ValueError, "outside development"):
            review.list_reviews(self.db, self.policy, self.criteria)
        with self.assertRaisesRegex(ValueError, "outside development"):
            review.audit_review(self.db, key, self.policy, self.criteria)

    def test_historical_audit_after_revocation_is_not_reauthorization(self):
        key = self.record(self.sign(self.claims()))
        self.policy["revoked"] = [self.reviewer]
        audited = review.audit_review(self.db, key, self.policy, self.criteria)
        self.assertTrue(audited["historical_signatures_verified"])
        self.assertFalse(audited["current_policy_matches"])
        self.assertFalse(audited["execution_authorized"])

    def test_verifier_unavailable_fails_before_ledger_creation(self):
        env = self.sign(self.claims())
        with patch.object(review, "OPENSSL", "/no/such/openssl"), self.assertRaises(FileNotFoundError):
            self.record(env)
        self.assertFalse(self.ledger.exists())
