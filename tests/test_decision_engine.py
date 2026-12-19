import unittest
from dataclasses import replace
from datetime import datetime, timezone, timedelta

from autotrader.market_conditions import MarketConditions, EPOCH
from autotrader.market_sessions import SessionClock
from autotrader.calendar_replay import CalendarTimeline
from autotrader.decision_context import derive_context
from autotrader.decision_engine import decide
from autotrader.decision_record import record_decision
from autotrader.opportunity_gate import OpportunityPolicy
from autotrader.opportunity_evidence import OpportunityEvidence
from unittest.mock import patch
from autotrader.tick_execution import EntryObservation

NOW = datetime(2020, 2, 3, 14, tzinfo=timezone.utc)
MS = (NOW - EPOCH) // timedelta(milliseconds=1)
POLICY = OpportunityPolicy(100, 50, 4, "a"*64)


def engines():
    return dict(conditions=MarketConditions(), sessions=SessionClock(),
                calendar=CalendarTimeline((), ()))


class DecisionTests(unittest.TestCase):
    def test_common_clock(self):
        ctx = derive_context(MS, **engines())
        self.assertEqual(ctx.asof_ms, MS)
        self.assertEqual(ctx.conditions.asof_ms, MS)
        self.assertEqual(ctx.session.utc, NOW)
        self.assertFalse(ctx.trading_authorized)

    def test_missing_calendar(self):
        result = decide(MS, **engines(), evidence=(), policy=POLICY)
        self.assertEqual(result.status, "abstain")
        self.assertEqual(result.reason, "calendar_not_clear")
        self.assertFalse(result.trading_authorized)

    def test_weekend(self):
        result = decide(MS - 2*86400000, **engines(), evidence=(), policy=POLICY)
        self.assertEqual(result.reason, "session_proxy_block")

    def test_restricted_clock(self):
        with self.assertRaises(ValueError):
            derive_context(1735689600000, **engines())

    def test_backdating(self):
        source = engines()
        derive_context(MS, **source)
        with self.assertRaises(ValueError):
            derive_context(MS-1, **source)

    def test_wrong_engine(self):
        source = engines()
        source["calendar"] = "clear"
        with self.assertRaises(ValueError):
            derive_context(MS, **source)

    def test_receipt_determinism(self):
        a = record_decision(MS, **engines(), evidence=(), policy=POLICY)
        b = record_decision(MS, **engines(), evidence=(), policy=POLICY)
        self.assertEqual(a, b)
        self.assertTrue(a.verify_integrity())
        self.assertFalse(a.trading_authorized)
        self.assertFalse(replace(a, payload=a.payload+b" ").verify_integrity())

    def test_context_mismatch(self):
        ctx = derive_context(MS, **engines())
        with self.assertRaises(ValueError):
            replace(ctx, asof_ms=MS+1)

    def test_future_duplicate_receipt_exclusion(self):
        digest = "a"*64
        item = OpportunityEvidence("a", digest, digest, digest, digest, digest,
            NOW-timedelta(days=30), NOW-timedelta(days=1), NOW, 4, 100,
            40, 30, 10, 20, 50, "volatility:normal")
        future = replace(item, available_at=NOW+timedelta(days=1))
        a = record_decision(MS, **engines(), evidence=(item,), policy=POLICY)
        b = record_decision(MS, **engines(), evidence=(future,item), policy=POLICY)
        self.assertEqual(a, b)
        with self.assertRaises(ValueError):
            record_decision(MS, **engines(), evidence=(item,item), policy=POLICY)

    def test_clear_calendar_missing_market(self):
        # Isolate orchestration with a synthetic calendar response.
        with patch.object(CalendarTimeline, "assess",
                          return_value=EntryObservation("clear", "fixture")):
            result = decide(MS, **engines(), evidence=(), policy=POLICY)
        self.assertEqual(result.reason, "conditions_not_ready")


if __name__ == "__main__":
    unittest.main()
