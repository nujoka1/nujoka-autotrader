import sqlite3
import tempfile
import unittest
from pathlib import Path
from autotrader.trial_registry import register_trial, finish_trial

class TrialTests(unittest.TestCase):
    def test_unique_attempt_and_terminal_outcome(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d)/"trials.sqlite"
            spec = dict(attempt="one", hypothesis="synthetic", candidate="cash",
                        config_sha256="a"*64, implementation_sha256="b"*64,
                        protocol_sha256="c"*64, start="2016-12-01", end="2017-01-01")
            trial = register_trial(db, spec)
            with self.assertRaises(sqlite3.IntegrityError):
                register_trial(db, spec)
            finish_trial(db, trial, "failed", "d"*64)
            with self.assertRaises(sqlite3.IntegrityError):
                finish_trial(db, trial, "completed", "e"*64)
            with self.assertRaises(sqlite3.IntegrityError):
                finish_trial(db, "f"*64, "completed", "e"*64)

    def test_reserved_dates_rejected_before_database_creation(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d)/"trials.sqlite"
            spec = dict(attempt="one", hypothesis="synthetic", candidate="cash",
                        config_sha256="a"*64, implementation_sha256="b"*64,
                        protocol_sha256="c"*64, start="2024-12-01", end="2025-02-01")
            with self.assertRaises(ValueError):
                register_trial(db, spec)
            self.assertFalse(db.exists())
