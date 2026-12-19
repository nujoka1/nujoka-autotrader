import unittest
from decimal import Decimal
from autotrader.drift_detector import Reference
from autotrader.drift_admission import assess_admission, require_qualified_reference

class DriftAdmissionTests(unittest.TestCase):
    def test_no_candidate(self):
        result=assess_admission()
        self.assertFalse(result.qualified)
        self.assertFalse(result.trading_authorized)
        self.assertEqual(result.reason,"inconclusive_no_candidate")
    def test_fixture_references_denied(self):
        for h in (4,6,8,10,12):
            with self.assertRaisesRegex(ValueError,"inconclusive_no_candidate"):
                require_qualified_reference(Reference(Decimal(0),Decimal(1),"a"*64,h))
    def test_claimed_receipt_denied(self):
        with self.assertRaises(ValueError):
            require_qualified_reference({"qualified":True,"threshold":12})
