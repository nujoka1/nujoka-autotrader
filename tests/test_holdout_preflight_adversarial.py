"""Synthetic-only adversarial checks; no production paths are opened."""
import errno
import json
import os
import stat
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from autotrader import holdout_preflight as h


class PreflightAdversarialTests(unittest.TestCase):
    def test_every_probe_failure_denies_authorization(self):
        for stage in ("current_context", "verify_development_canary",
                      "verify_denied_canary"):
            for error in (ValueError("fixture"), OSError(errno.EIO, "fixture"),
                          KeyError("fixture")):
                with self.subTest(stage=stage, error=type(error).__name__):
                    with patch.object(h, "current_context") as identity, patch.object(
                            h, "verify_development_canary") as positive, patch.object(
                            h, "verify_denied_canary") as negative, patch(
                            "builtins.print") as output:
                        probes = dict(current_context=identity,
                                      verify_development_canary=positive,
                                      verify_denied_canary=negative)
                        probes[stage].side_effect = error
                        self.assertEqual(h.main(), 1)
                        report = json.loads(output.call_args.args[0])
                        for key in ("passed", "research_authorized", "trading_authorized"):
                            self.assertIs(report[key], False)
                        if stage == "current_context":
                            positive.assert_not_called()
                            negative.assert_not_called()
                        elif stage == "verify_development_canary":
                            negative.assert_not_called()

    def test_success_still_requires_independent_attestation(self):
        with patch.object(h, "current_context"), patch.object(
                h, "verify_development_canary"), patch.object(h, "verify_denied_canary"):
            report = h.qualify()
        self.assertIs(report["operator_canary_existence_attestation_required"], True)
        for key in ("whole_dataset_provenance_verified",
                    "research_service_isolation_verified",
                    "historical_holdout_untouched_verified",
                    "research_authorized", "trading_authorized"):
            self.assertIs(report[key], False)

    def test_development_canary_requires_empty_file_without_reading(self):
        path = Path("/synthetic-development") / h.CANARY
        parent = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
        for size in (0, 1, 4096):
            marker = SimpleNamespace(st_mode=stat.S_IFREG | 0o644,
                                     st_uid=0, st_nlink=1, st_size=size)
            with self.subTest(size=size), patch.object(
                    Path, "resolve", return_value=path), patch.object(
                    Path, "stat", return_value=parent), patch.object(
                    os, "access", return_value=False), patch.object(
                    os, "open", return_value=42) as opened, patch.object(
                    os, "fstat", return_value=marker) as metadata, patch.object(
                    os, "read", side_effect=AssertionError("canary bytes must not be read")) as read, patch.object(
                    os, "close") as close:
                if size == 0:
                    h.verify_development_canary(path)
                else:
                    with self.assertRaises(ValueError):
                        h.verify_development_canary(path)
                opened.assert_called_once()
                metadata.assert_called_once_with(42)
                read.assert_not_called()
                close.assert_called_once_with(42)
