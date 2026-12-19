"""Exercise actual upstream engines with synthetic events."""
import unittest
from dataclasses import replace
from datetime import timedelta

from test_calendar_replay import BASE, T0, timeline
from autotrader.market_conditions import MarketConditions, ClosedMidBar, TimedQuote
from autotrader.market_sessions import SessionClock
from autotrader.opportunity_evidence import OpportunityEvidence
from autotrader.opportunity_gate import OpportunityPolicy
from autotrader.decision_engine import decide

D = "a"*64
POLICY = OpportunityPolicy(100, 50, 4, D)


def sources(event=None, spread=2):
    tracker = MarketConditions()
    for i in range(81, 0, -1):
        start = T0-i*900000
        tracker.update_bar(ClosedMidBar(start, start+900000, 220000,
                                        220020, 219980, 220000, 100))
    for i in range(22):
        stamp = T0+i*10
        tracker.update_quote(TimedQuote(stamp, stamp, stamp, 109999,
                            109999+(spread if i==21 else 2)))
    return dict(conditions=tracker, sessions=SessionClock(), calendar=timeline(event))


def candidate(name="a"):
    return OpportunityEvidence(name,D,D,D,D,D,BASE-timedelta(days=30),
        BASE-timedelta(days=1),BASE,4,100,40,30,10,20,50,"volatility:normal")


class IntegratedDecisionTests(unittest.TestCase):
    def test_rank_then_stale(self):
        engines = sources()
        a = candidate()
        b = replace(candidate("b"), gross_lower_points=35)
        future = replace(candidate("future"), available_at=BASE+timedelta(days=1))
        result = decide(T0+210, **engines, evidence=(a,future,b), policy=POLICY)
        self.assertEqual(result.status, "research_ranked")
        self.assertEqual(result.ranking.ranked_candidates, ("b","a"))
        self.assertEqual(len(result.ranking.assessments), 2)
        self.assertFalse(result.trading_authorized)
        reversed_result = decide(T0+210, **engines, evidence=(b,a), policy=POLICY)
        self.assertEqual(result, reversed_result)
        stale = decide(T0+2211, **engines, evidence=(a,b), policy=POLICY)
        self.assertEqual(stale.reason, "conditions_not_ready")

    def test_news_overrides_positive_evidence(self):
        result = decide(T0+210, **sources(BASE), evidence=(candidate(),), policy=POLICY)
        self.assertEqual(result.reason, "calendar_not_clear")

    def test_spread_stress_overrides_positive_evidence(self):
        result = decide(T0+210, **sources(spread=40), evidence=(candidate(),), policy=POLICY)
        self.assertEqual(result.reason, "conditions_not_ready")
        self.assertIn("wide_spread", result.context.conditions.stress_flags)
