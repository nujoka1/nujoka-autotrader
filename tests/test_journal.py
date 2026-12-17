import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from autotrader.journal import Journal

class JournalTests(unittest.TestCase):
    def test_restart(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"journal.db"
            with Journal(p) as j:
                self.assertEqual(j.append("a",{"kind":"test"}),1)
            with Journal(p) as j:
                self.assertEqual(j.read_after(),[(1,"a",{"kind":"test"})])
                self.assertEqual(j.append("a",{"kind":"test"}),1)
                self.assertEqual(j.append("b",{}),2)
                self.assertEqual(j.read_after(1),[(2,"b",{})])
    def test_conflict(self):
        with TemporaryDirectory() as d, Journal(Path(d)/"j.db") as j:
            j.append("a",{"v":1})
            with self.assertRaises(ValueError):
                j.append("a",{"v":2})
            self.assertEqual(j.read_after()[0][2],{"v":1})
    def test_nonfinite(self):
        with TemporaryDirectory() as d, Journal(Path(d)/"j.db") as j:
            with self.assertRaises(ValueError):
                j.append("a",{"v":float("nan")})
            self.assertEqual(j.read_after(),[])
