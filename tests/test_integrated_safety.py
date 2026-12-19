import tempfile
import unittest
from unittest.mock import patch
from autotrader.integrated_safety import assess_safety, record_safety
from autotrader.supervisor_health import Clock
from autotrader.supervisor_interlock import halt_status
from pathlib import Path
import json

class IntegratedSafetyTests(unittest.TestCase):
    def test_invalid_context(self):
        with tempfile.TemporaryDirectory() as root:
            result=assess_safety(root,None,None,None,None)
            self.assertEqual(result.worker_reason,"invalid_clock")
            self.assertEqual(result.recovery_status,"invalid_context")
            self.assertTrue(result.reconciliation_required)
            self.assertFalse(result.drift_qualified)
            self.assertFalse(result.trading_authorized)
            self.assertFalse(result.flatten_authorized)
    def test_component_failure(self):
        for name in ("assess_worker","assess_recovery","assess_drift"):
            with self.subTest(component=name), tempfile.TemporaryDirectory() as root:
                with patch("autotrader.integrated_safety."+name,side_effect=RuntimeError("injected")):
                    result=assess_safety(root,None,None,None,None)
                self.assertEqual(result.worker_reason,"component_failure")
                self.assertTrue(result.reconciliation_required)
                self.assertFalse(result.drift_qualified)
                self.assertFalse(result.trading_authorized)
                self.assertFalse(result.flatten_authorized)

    def test_persistent_fault_attribution(self):
        now=Clock("12345678-1234-1234-1234-123456789abc",1000,1000)
        with tempfile.TemporaryDirectory() as root:
            with patch("autotrader.integrated_safety.assess_recovery",side_effect=RuntimeError("injected")):
                result=record_safety(root,None,now,None,None)
            self.assertEqual(result.failed_component,"recovery")
            self.assertEqual(halt_status(root),"persistent_halt")
            data=json.loads((Path(root)/"integrated-safety.json").read_text())
            self.assertEqual(data["assessment"]["failed_component"],"recovery")
            self.assertTrue(data["assessment"]["reconciliation_required"])
            self.assertIs(data["trading_authorized"],False)
            self.assertIs(data["flatten_authorized"],False)
    def test_publication_failure_preserves_halt(self):
        now=Clock("12345678-1234-1234-1234-123456789abc",1000,1000)
        with tempfile.TemporaryDirectory() as root:
            with patch("autotrader.integrated_safety.publish",side_effect=OSError("injected disk failure")):
                result=record_safety(root,None,now,None,None)
            self.assertEqual(result.failed_component,"persistence")
            self.assertTrue(result.reconciliation_required)
            self.assertFalse(result.trading_authorized)
            self.assertEqual(halt_status(root),"persistent_halt")
            self.assertFalse((Path(root)/"integrated-safety.json").exists())
