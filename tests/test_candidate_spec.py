import unittest
from dataclasses import replace
from autotrader.candidate_spec import candidates, candidate_id

class CandidateSpecTests(unittest.TestCase):
    def test_distinct_stable_ids(self):
        specs = candidates()
        ids = [candidate_id(c) for c in specs]
        self.assertEqual(len(set(ids)), len(specs))
        self.assertEqual(ids, [candidate_id(c) for c in candidates()])

    def test_cash_control_and_timeframes(self):
        specs = candidates()
        self.assertEqual(sum(c.name == "cash" for c in specs), 1)
        self.assertEqual({c.timeframe_minutes for c in specs if c.name == "trend"}, {60,240})

    def test_unregistered_variant_rejected(self):
        with self.assertRaises(ValueError):
            candidate_id(replace(candidates()[1], window=21))
