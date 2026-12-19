import tempfile
import unittest
from unittest.mock import patch
from autotrader.integrated_safety import assess_safety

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
