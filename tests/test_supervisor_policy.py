import unittest
from dataclasses import replace
from autotrader.supervisor_policy import Heartbeats, entry_blockers

class SupervisorPolicyTests(unittest.TestCase):
    def test_fresh_heartbeats(self):
        self.assertEqual(entry_blockers(10000, Heartbeats(9999,9999,9999,9999)), ())

    def test_frozen_feed_and_dead_supervisor(self):
        beats = Heartbeats(310000,10000,310000,10000)
        self.assertEqual(entry_blockers(310001, beats),
                         ("stale_quote_received_ms", "stale_supervisor_ms"))

    def test_each_heartbeat_expires_independently(self):
        beats = Heartbeats(10000,10000,10000,10000)
        for name in beats.__dataclass_fields__:
            with self.subTest(name=name):
                self.assertEqual(entry_blockers(10000, replace(beats, **{name:8000})),
                                 ("stale_" + name,))

    def test_invalid_clock_and_missing_state(self):
        self.assertTrue(entry_blockers(10000, None))
        self.assertTrue(entry_blockers(10000, Heartbeats(10001,10000,10000,10000)))
        self.assertTrue(entry_blockers(10000, Heartbeats(10000,10000,10000,10000), max_age_ms=300000))
