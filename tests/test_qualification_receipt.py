import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from autotrader import qualification_receipt as q


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.args = (*[Path(str(i)) for i in range(5)],
                     date(2020, 1, 1), date(2020, 1, 31))
        self.kw = {"revision": "a"*40}
        self.source = {"status": "synthetic_consistent", "issues": [], "ticks": 2,
                       "fingerprints": {"raw_manifest": "a"*64, "raw_csv": "b"*64}}
        self.parity = {"raw_parquet_row_parity": True, "candle_row_parity": True,
                       "ticks": 2, "fingerprints": dict(self.source["fingerprints"])}
        self.s = patch.object(q, "qualify_synthetic_month", return_value=self.source).start()
        self.p = patch.object(q, "audit_month", return_value=self.parity).start()
        self.addCleanup(patch.stopall)

    def test_replay(self):
        r = q.issue(*self.args, **self.kw)
        self.assertEqual(q.verify(r, *self.args, **self.kw), r)
        self.assertFalse(r.research_accepted)
        self.assertFalse(r.trading_authorized)

    def test_quarantine(self):
        self.source["issues"] = ["missing"]
        with self.assertRaises(ValueError):
            q.issue(*self.args, **self.kw)

    def test_mismatch(self):
        self.parity["fingerprints"]["raw_csv"] = "c"*64
        with self.assertRaises(ValueError):
            q.issue(*self.args, **self.kw)

    def test_mutation(self):
        self.s.side_effect = [self.source, dict(self.source, ticks=3)]
        with self.assertRaises(ValueError):
            q.issue(*self.args, **self.kw)

    def test_revision_substitution(self):
        r = q.issue(*self.args, **self.kw)
        with self.assertRaises(ValueError):
            q.verify(r, *self.args, revision="b"*40)

    def test_reserved_before_audit(self):
        with self.assertRaises(ValueError):
            q.issue(*self.args[:5], date(2025,1,1), date(2025,1,31), **self.kw)
        self.s.assert_not_called()
        self.p.assert_not_called()
