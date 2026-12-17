import unittest
import tempfile
from pathlib import Path
from decimal import Decimal as D
from autotrader.execution_ledger import Ledger
from autotrader.shadow_runtime import run,parse,PERIOD
from autotrader.tick_execution import Tick

def quotes():
    return [Tick(0,105000,105001),Tick(PERIOD,105010,105011),Tick(2*PERIOD,105020,105021),Tick(3*PERIOD+100,105030,105031),Tick(3*PERIOD+200,105300,105301),Tick(3*PERIOD+400,105300,105301)]

class ShadowTests(unittest.TestCase):
    def test_small_account_rejects(self):
        with tempfile.TemporaryDirectory() as d, Ledger(Path(d)/"a.sqlite") as l:
            r=run(quotes(),l,lookback=2)
            self.assertEqual(r["closed"],0)
            self.assertGreater(r["rejected"],0)
            self.assertTrue(l.halted())
    def test_paper_fill_and_exit(self):
        with tempfile.TemporaryDirectory() as d, Ledger(Path(d)/"a.sqlite") as l:
            r=run(quotes(),l,initial=D(10000),minimum=D(100),step=D(100),lookback=2)
            self.assertEqual(r["closed"],1)
            self.assertGreater(D(r["balance"]),D(10000))
            self.assertIsNone(l.active())
            self.assertTrue(l.halted())
    def test_restart_blocks(self):
        with tempfile.TemporaryDirectory() as d, Ledger(Path(d)/"a.sqlite") as l:
            run([],l)
            with self.assertRaises(ValueError):
                run([],l)
    def test_invalid_stream_halts(self):
        with tempfile.TemporaryDirectory() as d, Ledger(Path(d)/"a.sqlite") as l:
            with self.assertRaises(ValueError):
                run([Tick(2,100,101),Tick(1,100,101)],l)
            self.assertTrue(l.halted())
    def test_parse(self):
        self.assertEqual(parse('{"ms":1,"bid":100,"ask":101}'),Tick(1,100,101))
        with self.assertRaises(ValueError):
            parse('{"ms":1,"bid":101,"ask":100}')
    def test_open_unresolved(self):
        with tempfile.TemporaryDirectory() as d, Ledger(Path(d)/"a.sqlite") as l:
            r=run(quotes()[:4],l,initial=D(10000),minimum=D(100),step=D(100),lookback=2)
            self.assertTrue(r["open_position"])
            self.assertEqual(l.active()[1],"simulated_open")
            self.assertTrue(l.halted())
