import sqlite3
import json
from autotrader.experiment_registry import identity
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal as D
from autotrader.candidate_spec import candidates, candidate_id
from autotrader.cost_accounting import RoundTrip
from autotrader.synthetic_trial import evaluate_fixture

class SyntheticTrialTests(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "trials.db"
            c = candidates()[1]
            spec = {"attempt":"one", "candidate":candidate_id(c), "hypothesis":c.hypothesis,
                    "config_sha256":"a"*64, "implementation_sha256":"b"*64,
                    "protocol_sha256":"c"*64, "start":"2017-01-01", "end":"2017-02-01"}
            def fixture():
                with sqlite3.connect(db) as conn:
                    self.assertEqual(conn.execute("SELECT count(*) FROM trials").fetchone()[0], 1)
                return [RoundTrip(D(1000), D("1.1"), D("1.101"), D("0.2"), D("0"), 1)]
            report = evaluate_fixture(db, spec, c, fixture)
            self.assertEqual(D(report["diagnostics"]["net"]), D("0.8"))
            self.assertFalse(report["trading_authorized"])
            saved = json.loads((Path(tmp) / ("synthetic-" + report["trial"] + ".json")).read_text())
            self.assertEqual(saved, report)
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute("SELECT evidence FROM outcomes WHERE id=?", (report["trial"],)).fetchone()[0], identity(saved))
            with self.assertRaises(sqlite3.IntegrityError):
                evaluate_fixture(db, spec, c, lambda: self.fail("duplicate ran"))
            cash = candidates()[0]
            spec.update(attempt="two", candidate=candidate_id(cash), hypothesis=cash.hypothesis)
            self.assertEqual(evaluate_fixture(db, spec, cash, lambda: [])["closed_trades"], 0)
            spec.update(attempt="three")
            with self.assertRaises(ValueError):
                evaluate_fixture(db, spec, cash, lambda: [RoundTrip(D(1000), D("1.1"), D("1.101"), D("0.2"), D("0"), 1)])
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM outcomes WHERE status='failed'").fetchone()[0], 1)
