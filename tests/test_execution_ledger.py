import tempfile
import unittest
from pathlib import Path
from decimal import Decimal as D
from autotrader.execution_ledger import Ledger
from autotrader.risk_gate import Snapshot

def snapshot():
    return Snapshot(D(1000),D(1000),D(1000),D(1000),D("1.05"),D("1.0501"),D(100),D(100),D(10000),D(".05"),D(".001"),D(".0001"),10000,9900,9900,True,True,False,True)

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"state.sqlite"
    def test_default_halt(self):
        with Ledger(self.path) as l:
            self.assertTrue(l.halted())
            with self.assertRaises(ValueError):
                l.reserve("a",1,snapshot())
    def test_duplicate(self):
        with Ledger(self.path) as l:
            l.arm_simulation()
            self.assertTrue(l.reserve("a",1,snapshot())["created"])
            self.assertFalse(l.reserve("a",1,snapshot())["created"])
            with self.assertRaises(ValueError):
                l.reserve("a",-1,snapshot())
            with self.assertRaises(ValueError):
                l.reserve("b",1,snapshot())
    def test_restart(self):
        with Ledger(self.path) as l:
            l.arm_simulation()
            l.reserve("a",1,snapshot())
        with Ledger(self.path) as l:
            self.assertTrue(l.halted())
            self.assertEqual(l.active(),("a","reserved"))
            with self.assertRaises(ValueError):
                l.arm_simulation()
            l.transition("a","cancelled","offline resolution")
            l.arm_simulation()
            self.assertFalse(l.halted())
    def test_unknown(self):
        with Ledger(self.path) as l:
            l.arm_simulation()
            l.reserve("a",1,snapshot())
            l.transition("a","unknown","simulated ambiguity")
            self.assertTrue(l.halted())
            with self.assertRaises(ValueError):
                l.arm_simulation()
    def test_lifecycle(self):
        with Ledger(self.path) as l:
            l.arm_simulation()
            l.reserve("a",1,snapshot())
            l.transition("a","simulated_open","offline fill")
            l.transition("a","simulated_closed","offline exit")
            self.assertIsNone(l.active())
            with self.assertRaises(ValueError):
                l.transition("a","reserved","invalid")
            self.assertFalse(l.reserve("a",1,snapshot())["created"])
    def test_second_connection_halts(self):
        with Ledger(self.path) as a:
            a.arm_simulation()
            with Ledger(self.path) as b:
                self.assertTrue(a.halted())
                b.arm_simulation()
                a.reserve("a",1,snapshot())
                with self.assertRaises(ValueError):
                    b.reserve("b",1,snapshot())
    def test_halt_blocks_open(self):
        with Ledger(self.path) as l:
            l.arm_simulation()
            l.reserve("a",1,snapshot())
            l.halt("test")
            with self.assertRaises(ValueError):
                l.transition("a","simulated_open","offline fill")
