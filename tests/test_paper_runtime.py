import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from autotrader.journal import Journal
from autotrader.paper_runtime import parse_quote, run

def line(minute):
    return '{"timestamp":"2024-01-15T12:%02d:00+00:00","bid":"1.1","ask":"1.1001"}\n' % minute

class RuntimeTests(unittest.TestCase):
    def test_prefix_and_journal(self):
        with TemporaryDirectory() as d, Journal(Path(d)/"run.db") as j:
            reports=list(run(io.StringIO(line(0)+line(1)),j,window=2))
            self.assertEqual(len(reports),2)
            self.assertEqual(reports[1]["reports"]["trend"]["trades"],0)
            self.assertEqual(len(j.read_after()),2)
    def test_duplicate_rejected(self):
        with TemporaryDirectory() as d, Journal(Path(d)/"run.db") as j:
            with self.assertRaises(ValueError):
                list(run(io.StringIO(line(0)*2),j))
            self.assertEqual(len(j.read_after()),1)
    def test_nonempty_journal_rejected(self):
        with TemporaryDirectory() as d, Journal(Path(d)/"run.db") as j:
            j.append("existing",{})
            with self.assertRaises(ValueError):
                list(run(io.StringIO(line(0)),j))
    def test_limit(self):
        with TemporaryDirectory() as d, Journal(Path(d)/"run.db") as j:
            self.assertEqual(len(list(run(io.StringIO(line(0)+line(1)),j,max_quotes=1))),1)
    def test_invalid_fields(self):
        with self.assertRaises(ValueError):
            parse_quote('{"timestamp":"2024-01-15T12:00:00","bid":"1","ask":"2"}')
    def test_oversize(self):
        with self.assertRaises(ValueError):
            parse_quote(" "*4097)
