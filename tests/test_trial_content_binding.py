"""Content-binding tests use only explicit, invented in-memory trades."""
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from copy import deepcopy
from decimal import Decimal as D, localcontext, ROUND_DOWN
from pathlib import Path
from unittest.mock import patch

from autotrader import trial_binding as binding, trial_registry as registry, synthetic_trial
from autotrader.candidate_spec import candidates
from autotrader.cost_accounting import RoundTrip
from autotrader.experiment_registry import identity


class TrialContentBindingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "trials.sqlite"
        self.kw = dict(attempt="one", candidate=candidates()[1], start="2017-01-01",
                       end="2017-02-01", declared_git_revision="a"*40,
                       trades=(RoundTrip(D("1000"), D("1.1"), D("1.101"),
                                         D("0.2"), D("0"), 1),))

    def run_bound(self, **kw):
        return binding.evaluate_bound_fixture(self.db, **{**self.kw, **kw})

    def path(self, trial):
        return self.root / ("synthetic-bound-" + trial + ".json")

    def test_receipt_precedes_calculation_and_byte_hash_pins_report(self):
        original = binding._build_report
        def build(trial, spec, rows):
            saved, outcome = registry.read_trial(self.db, trial)
            self.assertEqual(saved, spec)
            self.assertEqual(saved["binding"]["input"]["sha256"], identity(rows))
            if outcome is not None:
                self.fail("calculation before terminal expected")
            return original(trial, spec, rows)
        # Registry completion itself replays inside its write transaction.
        with patch.object(binding, "_build_report", side_effect=build):
            report = self.run_bound()
        trial = report["trial"]
        spec, result = registry.read_trial(self.db, trial)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["evidence"], hashlib.sha256(self.path(trial).read_bytes()).hexdigest())
        self.assertEqual(spec["config_sha256"], identity(spec["binding"]["configuration"]))
        self.assertEqual(spec["implementation_sha256"], identity(spec["binding"]["implementation"]))
        self.assertEqual(spec["protocol_sha256"], identity(spec["binding"]["protocol"]))
        self.assertEqual(spec["binding"]["protocol"]["seed"], 0)
        self.assertEqual(spec["binding"]["implementation"]["declared_git_revision"], "a"*40)
        self.assertEqual(D(report["outcomes_usd"][0]), D("0.8"))
        self.assertFalse(report["research_accepted"])
        self.assertFalse(report["trading_authorized"])
        self.assertEqual(binding.verify_completed_fixture(self.db, trial), report)

    def test_exact_bytes_tamper_even_when_json_equivalent_fails(self):
        report = self.run_bound()
        path = self.path(report["trial"])
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "byte checksum"):
            binding.verify_completed_fixture(self.db, report["trial"])

    def test_input_change_changes_fingerprint_and_duplicate_attempt_is_rejected(self):
        a = self.run_bound()
        trade = RoundTrip(D("1000"), D("1.1"), D("1.102"), D("0.2"), D("0"), 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_bound(trades=(trade,))
        b = self.run_bound(attempt="two", trades=(trade,))
        self.assertNotEqual(a["receipt"]["binding"]["input"], b["receipt"]["binding"]["input"])

    def test_decimal_context_is_deterministic(self):
        with localcontext() as ctx:
            ctx.prec = 2
            ctx.rounding = ROUND_DOWN
            report = self.run_bound()
        self.assertEqual(D(report["outcomes_usd"][0]), D("0.8"))
        self.assertEqual(binding.verify_completed_fixture(self.db, report["trial"]), report)

    def test_scientific_notation_uses_fixed_capitals(self):
        trade = RoundTrip(D("1E+10"), D("1"), D("2"), D("0"), D("0"), 1)
        with localcontext() as ctx:
            ctx.capitals = 0
            report = self.run_bound(trades=(trade,))
        self.assertEqual(report["inputs"][0]["units"], "1E+10")
        self.assertEqual(binding.verify_completed_fixture(self.db, report["trial"]), report)

    def test_invalid_date_rejected_before_input_or_source_reads(self):
        with patch.object(binding, "_encode_inputs", side_effect=AssertionError("input inspected")), \
             patch.object(binding, "_implementation", side_effect=AssertionError("source opened")), \
             self.assertRaisesRegex(ValueError, "outside development"):
            self.run_bound(end="2025-02-01")
        self.assertFalse(self.db.exists())

    def test_callback_and_mutable_iterable_are_rejected_without_calling(self):
        for value in (lambda: self.fail("producer called"), list(self.kw["trades"])):
            with self.subTest(value=type(value)), self.assertRaisesRegex(ValueError, "immutable"):
                self.run_bound(trades=value)
            self.assertFalse(self.db.exists())

    def test_nonfinite_and_oversized_fixture_rejected_before_registration(self):
        for value in (D("NaN"), D("1e101"), D("1e-101")):
            trade = RoundTrip(value, D("1.1"), D("1.101"), D("0"), D("0"), 1)
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.run_bound(trades=(trade,))
            self.assertFalse(self.db.exists())

    def test_invalid_revision_and_cash_exposure_rejected(self):
        with self.assertRaisesRegex(ValueError, "git revision"):
            self.run_bound(declared_git_revision="main")
        with self.assertRaisesRegex(ValueError, "cash control"):
            self.run_bound(candidate=candidates()[0])
        self.assertFalse(self.db.exists())

    def test_legacy_runner_cannot_execute_bound_receipt(self):
        report = self.run_bound()
        spec = deepcopy(report["receipt"])
        spec["attempt"] = "two"
        with self.assertRaisesRegex(ValueError, "content-bound"):
            synthetic_trial.evaluate_fixture(self.db, spec, self.kw["candidate"],
                                             lambda: self.fail("producer ran"))

    def test_binding_identity_tamper_rejected_before_registration(self):
        spec = self.run_bound()["receipt"]
        spec["attempt"] = "two"
        spec["binding"]["configuration"]["window"] = 21
        with self.assertRaisesRegex(ValueError, "configuration"):
            registry.register_trial(self.db, spec)

    def test_direct_completion_requires_published_matching_bytes(self):
        spec = self.run_bound()["receipt"]
        spec["attempt"] = "two"
        trial = registry.register_trial(self.db, spec)
        with self.assertRaises(FileNotFoundError):
            registry.finish_trial(self.db, trial, "completed", "d"*64)
        self.assertIsNone(registry.read_trial(self.db, trial)[1])

    def test_publication_mutation_leaves_pending(self):
        original = binding.publish
        def corrupt(path, report):
            original(path, report)
            path.write_bytes(path.read_bytes() + b" ")
        with patch.object(binding, "publish", side_effect=corrupt), \
             self.assertRaisesRegex(ValueError, "byte checksum"):
            self.run_bound()
        pending = registry.list_pending_trials(self.db)
        self.assertEqual(len(pending), 1)
        self.assertTrue(self.path(pending[0]["trial"]).exists())

    def test_forged_report_digest_is_not_sufficient_for_completion(self):
        spec = self.run_bound()["receipt"]
        spec["attempt"] = "two"
        trial = registry.register_trial(self.db, spec)
        rows = binding._encode_inputs(self.kw["trades"])
        report = binding._build_report(trial, spec, rows)
        report["outcomes_usd"] = ["1000000"]
        data = json.dumps(report).encode()
        self.path(trial).write_bytes(data)
        with self.assertRaisesRegex(ValueError, "replay mismatch"):
            registry.finish_trial(self.db, trial, "completed", hashlib.sha256(data).hexdigest())
        self.assertIsNone(registry.read_trial(self.db, trial)[1])

    def test_changed_source_or_interpreter_fails_replay(self):
        report = self.run_bound()
        impl = deepcopy(report["receipt"]["binding"]["implementation"])
        impl["sources"]["cost_accounting.py"] = "d"*64
        with patch.object(binding, "_implementation", return_value=impl), \
             self.assertRaisesRegex(ValueError, "implementation or interpreter changed"):
            binding.verify_completed_fixture(self.db, report["trial"])

    def test_report_alias_rejected_before_read(self):
        report = self.run_bound()
        path = self.path(report["trial"])
        target = self.root / "other.json"
        os.rename(path, target)
        path.symlink_to(target)
        with patch.object(binding, "_read_report", side_effect=AssertionError("read")), \
             self.assertRaisesRegex(ValueError, "alias"):
            binding.verify_completed_fixture(self.db, report["trial"])

    def test_pending_and_legacy_records_not_accepted_by_verifier(self):
        spec = self.run_bound()["receipt"]
        spec["attempt"] = "two"
        trial = registry.register_trial(self.db, spec)
        with self.assertRaisesRegex(ValueError, "no completed"):
            binding.verify_completed_fixture(self.db, trial)
        spec.pop("binding")
        spec["attempt"] = "three"
        trial = registry.register_trial(self.db, spec)
        registry.finish_trial(self.db, trial, "completed", "d"*64)
        with self.assertRaisesRegex(ValueError, "unbound"):
            binding.verify_completed_fixture(self.db, trial)

    def test_calculation_failure_has_terminal_failure_no_report(self):
        bad = RoundTrip(D("-1"), D("1.1"), D("1.101"), D("0.2"), D("0"), 1)
        with self.assertRaises(ValueError):
            self.run_bound(trades=(bad,))
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT status FROM outcomes").fetchone()[0], "failed")
        self.assertFalse(list(self.root.glob("synthetic-bound-*.json")))

    def test_cash_control_bound_without_trades(self):
        report = self.run_bound(candidate=candidates()[0], trades=())
        self.assertEqual(report["closed_trades"], 0)
        self.assertEqual(binding.verify_completed_fixture(self.db, report["trial"]), report)
