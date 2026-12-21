"""Synthetic trial-store and failure-injection tests; no historical data."""
import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
from unittest.mock import patch

from autotrader import synthetic_trial, trial_registry as registry
from autotrader.candidate_spec import candidates, candidate_id
from autotrader.experiment_registry import identity


class TrialLifecycleAdmissionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root/"trials.sqlite"
        self.candidate = candidates()[0]
        self.spec = dict(attempt="one", hypothesis=self.candidate.hypothesis,
                         candidate=candidate_id(self.candidate), config_sha256="a"*64,
                         implementation_sha256="b"*64, protocol_sha256="c"*64,
                         start="2016-12-01", end="2017-01-01")

    def register(self):
        return registry.register_trial(self.db,self.spec)

    def run_fixture(self, fixture=lambda: []):
        return synthetic_trial.evaluate_fixture(self.db,self.spec,self.candidate,fixture)

    def report_path(self):
        return self.root/("synthetic-"+identity(self.spec)+".json")

    def test_spec_requires_canonical_dates_before_database_creation(self):
        for fields in ({"start":"20161201"},{"end":"2025-01-02"},{"attempt":"one "},
                       {"start":"2016-12-00"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                registry.register_trial(self.db,{**self.spec,**fields})
            self.assertFalse(self.db.exists())

    def test_missing_terminal_and_pending_reads_never_create_database(self):
        with self.assertRaises(sqlite3.OperationalError):
            registry.finish_trial(self.db,"a"*64,"failed","b"*64)
        with self.assertRaises(sqlite3.OperationalError):
            registry.list_pending_trials(self.db)
        self.assertFalse(self.db.exists())

    def test_legacy_or_preexisting_empty_store_rejected_without_rewrite(self):
        for legacy in (False,True):
            with self.subTest(legacy=legacy):
                if legacy:
                    with sqlite3.connect(self.db) as conn:
                        conn.execute("CREATE TABLE trials (id TEXT PRIMARY KEY, attempt TEXT, spec TEXT)")
                else:
                    self.db.touch()
                before=self.db.read_bytes()
                with self.assertRaisesRegex(ValueError,"legacy or unknown"):
                    self.register()
                self.assertEqual(self.db.read_bytes(),before)
                self.db.unlink()

    def test_database_alias_and_hardlink_rejected_before_sqlite_open(self):
        target=self.root/"source"
        target.write_text("fixture")
        self.db.symlink_to(target)
        with patch.object(sqlite3,"connect",side_effect=AssertionError("database opened")), self.assertRaisesRegex(ValueError,"alias"):
            self.register()
        self.db.unlink()
        os.link(target,self.db)
        with patch.object(sqlite3,"connect",side_effect=AssertionError("database opened")), self.assertRaisesRegex(ValueError,"single-link"):
            registry.list_pending_trials(self.db)

    def test_sidecar_and_root_alias_rejected_before_database_reservation(self):
        for suffix in ("-wal","-shm","-journal"):
            sidecar=self.db.with_name(self.db.name+suffix)
            sidecar.symlink_to(self.root/"missing")
            try:
                with patch.object(registry,"_reserve",side_effect=AssertionError("reserved")), self.assertRaisesRegex(ValueError,"alias"):
                    self.register()
            finally:
                sidecar.unlink()
        link=self.root/"alias"
        dest=self.root/"real"
        dest.mkdir()
        link.symlink_to(dest,target_is_directory=True)
        with patch.object(registry,"_reserve",side_effect=AssertionError("reserved")), self.assertRaisesRegex(ValueError,"alias"):
            registry.register_trial(link/"trials.db",self.spec)

    def test_append_only_triggers_block_update_delete_replace_and_orphan(self):
        trial=self.register()
        registry.finish_trial(self.db,trial,"completed","d"*64)
        with sqlite3.connect(self.db) as conn:
            for statement in ("UPDATE trials SET attempt='changed'","DELETE FROM trials",
                              "INSERT OR REPLACE INTO trials SELECT * FROM trials",
                              "UPDATE outcomes SET status='failed'","DELETE FROM outcomes",
                              "INSERT OR REPLACE INTO outcomes SELECT * FROM outcomes"):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(statement)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO outcomes VALUES (?,?,?,?)",("f"*64,"failed","a"*64,"2024-01-01T00:00:00+00:00"))
            self.assertEqual(conn.execute("SELECT status FROM outcomes").fetchone()[0],"completed")
            self.assertEqual(conn.execute("SELECT count(*) FROM trials").fetchone()[0],1)

    def test_schema_tampering_denied_before_new_attempt_or_outcome(self):
        trial=self.register()
        with sqlite3.connect(self.db) as conn:
            conn.execute("DROP TRIGGER trials_no_update")
        for fn in (lambda: registry.register_trial(self.db,{**self.spec,"attempt":"two"}),
                   lambda: registry.finish_trial(self.db,trial,"failed","d"*64),
                   lambda: registry.list_pending_trials(self.db)):
            with self.subTest(fn=fn), self.assertRaisesRegex(ValueError,"schema or append-only"):
                fn()

    def test_metadata_mixed_scope_rejected_before_spec_decode(self):
        self.register()
        trigger=dict(registry.TRIGGERS)["trials_no_update"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("DROP TRIGGER trials_no_update")
            conn.execute("UPDATE trials SET start='2025-01-01', end='2025-02-01'")
            conn.execute(trigger)
        with patch.object(registry.json,"loads",side_effect=AssertionError("spec decoded")), self.assertRaisesRegex(ValueError,"outside development"):
            registry.list_pending_trials(self.db)

    def test_pending_inspection_and_explicit_terminal_outcome(self):
        trial=self.register()
        pending=registry.list_pending_trials(self.db)
        self.assertEqual(len(pending),1)
        self.assertEqual(pending[0]["trial"],trial)
        self.assertEqual(pending[0]["attempt"],"one")
        with self.assertRaises(sqlite3.IntegrityError):
            registry.register_trial(self.db,{**self.spec,"config_sha256":"f"*64})
        registry.finish_trial(self.db,trial,"aborted","d"*64)
        self.assertEqual(registry.list_pending_trials(self.db),[])

    def test_new_database_is_owner_only(self):
        self.register()
        self.assertEqual(self.db.stat().st_mode & 0o077, 0)

    def test_concurrent_duplicate_attempt_has_one_registration(self):
        self.register()
        barrier=Barrier(2)
        spec={**self.spec,"attempt":"concurrent"}
        def attempt():
            barrier.wait(timeout=5)
            try:
                return registry.register_trial(self.db,spec)
            except sqlite3.IntegrityError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _: attempt(), range(2)))
        self.assertEqual(results.count(identity(spec)),1)
        self.assertEqual(results.count(None),1)
        self.assertEqual(len(registry.list_pending_trials(self.db)),2)

    def test_tampered_spec_fails_terminal_and_pending_identity_checks(self):
        trial=self.register()
        trigger=dict(registry.TRIGGERS)["trials_no_update"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("DROP TRIGGER trials_no_update")
            conn.execute("UPDATE trials SET spec=?",(json.dumps({**self.spec,"hypothesis":"different"}),))
            conn.execute(trigger)
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            registry.list_pending_trials(self.db)
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            registry.finish_trial(self.db,trial,"failed","d"*64)

    def test_clock_regression_leaves_attempt_pending(self):
        with patch.object(registry,"_now",return_value="2024-01-02T00:00:00+00:00"):
            trial=self.register()
        with patch.object(registry,"_now",return_value="2024-01-01T00:00:00+00:00"), self.assertRaisesRegex(ValueError,"clock moved backwards"):
            registry.finish_trial(self.db,trial,"completed","d"*64)
        self.assertEqual(registry.list_pending_trials(self.db)[0]["trial"],trial)

    def test_tampered_terminal_metadata_blocks_further_registration(self):
        trial=self.register()
        registry.finish_trial(self.db,trial,"completed","d"*64)
        trigger=dict(registry.TRIGGERS)["outcomes_no_update"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("DROP TRIGGER outcomes_no_update")
            conn.execute("UPDATE outcomes SET evidence='invalid'")
            conn.execute(trigger)
        with self.assertRaisesRegex(ValueError,"digest"):
            registry.register_trial(self.db,{**self.spec,"attempt":"two"})
        with self.assertRaisesRegex(ValueError,"digest"):
            registry.list_pending_trials(self.db)

    def test_fixture_interrupt_is_aborted_before_publication(self):
        def interrupted():
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.run_fixture(interrupted)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT status FROM outcomes").fetchone()[0],"aborted")
        self.assertFalse(self.report_path().exists())
        self.assertEqual(registry.list_pending_trials(self.db),[])

    def test_conflicting_report_prevents_fixture_and_leaves_pending(self):
        path=self.report_path()
        path.write_text("existing synthetic evidence")
        with self.assertRaises(FileExistsError):
            self.run_fixture(lambda: self.fail("fixture was called"))
        self.assertEqual(path.read_text(),"existing synthetic evidence")
        self.assertEqual(len(registry.list_pending_trials(self.db)),1)

    def test_publication_failure_after_link_preserves_pending_and_never_retries(self):
        actual=synthetic_trial.publish
        def partial(path,report):
            actual(path,report)
            raise OSError("synthetic post-publication failure")
        with patch.object(synthetic_trial,"publish",side_effect=partial), self.assertRaises(OSError):
            self.run_fixture()
        self.assertTrue(self.report_path().exists())
        self.assertEqual(len(registry.list_pending_trials(self.db)),1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_fixture(lambda: self.fail("duplicate producer called"))

    def test_terminal_write_failure_does_not_rewrite_published_report(self):
        with patch.object(synthetic_trial,"finish_trial",side_effect=OSError("synthetic terminal failure")), self.assertRaises(OSError):
            self.run_fixture()
        self.assertTrue(self.report_path().exists())
        self.assertEqual(len(registry.list_pending_trials(self.db)),1)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM outcomes").fetchone()[0],0)
