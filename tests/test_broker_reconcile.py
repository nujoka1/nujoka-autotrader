import unittest
import tempfile
from pathlib import Path
from dataclasses import replace
from decimal import Decimal as D
from autotrader.broker_reconcile import BrokerSnapshot,compare,money,reconcile
from autotrader.execution_ledger import Ledger

def snapshot():
    return BrokerSnapshot("demo-test","demo","USD",D(100),D(100),D(100),(),(),1000,True,True)

class ReconcileTests(unittest.TestCase):
    def test_money(self):
        self.assertEqual(money(1999912,2),D("19999.12"))
        self.assertEqual(money(123,8),D(".00000123"))
        with self.assertRaises(ValueError):
            money(1,9)
    def test_flat(self):
        self.assertEqual(compare(snapshot(),"demo-test",1001),())
    def test_position(self):
        self.assertIn("unexpected_positions",compare(replace(snapshot(),position_ids=(1,)),"demo-test",1001))
    def test_order(self):
        self.assertIn("unexpected_orders",compare(replace(snapshot(),order_ids=(1,)),"demo-test",1001))
    def test_identity(self):
        self.assertIn("account_mismatch",compare(snapshot(),"other",1001))
    def test_permissions(self):
        self.assertIn("incomplete_or_unverified",compare(replace(snapshot(),permissions_verified=False),"demo-test",1001))
    def test_stale(self):
        self.assertIn("stale_or_invalid_clock",compare(snapshot(),"demo-test",4001))
    def test_invalid_money(self):
        self.assertIn("invalid_financial_state",compare(replace(snapshot(),equity=D("NaN")),"demo-test",1001))
    def test_unresolved(self):
        self.assertIn("unresolved_local_reservation",compare(snapshot(),"demo-test",1001,("x","unknown")))
    def test_halt_and_no_auto_rearm(self):
        with tempfile.TemporaryDirectory() as d, Ledger(Path(d)/"state.sqlite") as ledger:
            ledger.arm_simulation()
            r=reconcile(ledger,replace(snapshot(),position_ids=(1,)),"demo-test",1001)
            self.assertFalse(r["dispatch_authorized"])
            self.assertTrue(ledger.halted())
            r=reconcile(ledger,snapshot(),"demo-test",1001)
            self.assertTrue(r["consistent_flat_snapshot"])
            self.assertFalse(r["dispatch_authorized"])
            self.assertTrue(ledger.halted())
