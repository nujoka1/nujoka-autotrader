"""Synthetic EURUSD sizing. Alternative policies exist only inside these tests."""
from collections import Counter
from dataclasses import replace
from decimal import Decimal as D
from itertools import product
from unittest import TestCase
from unittest.mock import patch

import test_fxpro_exit_stress as helpers
from autotrader import fxpro_exit_stress as stress, paper_fixture as runner
from autotrader.pullback_research_protocol import SCENARIOS
from autotrader.risk_gate import Policy, Snapshot
from autotrader.stressed_sizing import assess_stressed


# Long and short quotes, mark-to-stop, baseline extras and loss at 1k
# under the second veto, taken from the generated intraday fixtures.
ROWS = (
    ((110156, 110159), (109842, 109845), 34, 15, 181),
    ((110154, 110161), (109840, 109847), 32, 30, 222),
    ((110160, 110163), (109838, 109841), 38, 15, 200),
)


def snapshot(balance, scenario, slot):
    long, short, stop, extra, _ = ROWS[scenario]
    bid, ask = short if slot == 2 else long
    b = D(balance)
    return Snapshot(b, b, b, b, D(bid)/100000, D(ask)/100000, D(1000), D(1000),
                    D(50000000), D(".0001"), D(stop)/100000, D(extra)/100000,
                    1000, 1000, 1000, True, True, False, True)


class UnifiedTests(TestCase):
    def test_grid_against_independent_enumeration(self):
        counts = Counter()
        for b, bp, cap, i, slot in product((100, 250, 500, 1000, 2500), (25, 50, 75, 100),
                                           (1, 2, 3, 5, 10, 20, 30), range(3), range(4)):
            s = snapshot(b, i, slot)
            p = Policy(risk_fraction=D(bp)/10000, max_leverage=D(cap))
            cfg = SCENARIOS[i]
            limits = stress.allowance(cfg.costs, cfg.timing)
            old = assess_stressed(s, p, cfg.costs, symbol="EURUSD", account_currency="USD")
            new = stress.unified(s, p, cfg.costs, cfg.timing, limits)
            fixed = D("0.30") if i == 1 else D("0.15")
            variable = D(ROWS[i][-1])/100 - fixed
            feasible = [1000*k for k in range(1, 11)
                        if fixed + variable*k <= b*p.risk_fraction
                        and 2*s.ask*1000*k <= (b-fixed)*cap]
            self.assertEqual(new.risk.units, max(feasible, default=0))
            self.assertEqual(new.risk.allowed, bool(feasible))
            if not old.risk.allowed:
                self.assertEqual(new, old)
                counts["entry"] += 1
            elif not feasible:
                self.assertEqual(new.risk.reason, "exit_stress_minimum_exceeds_budget")
                counts["exit"] += 1
            elif old.risk.units == new.risk.units:
                self.assertEqual(old, new)
                counts["unchanged"] += 1
            else:
                self.assertLess(new.risk.units, old.risk.units)
                counts["reduced"] += 1
        self.assertEqual(counts, dict(entry=824, exit=88, unchanged=444, reduced=324))

    def test_stale_and_changed_limits(self):
        cfg = SCENARIOS[0]
        limits = stress.allowance(cfg.costs, cfg.timing)
        s = snapshot(2500, 0, 0)
        stale = stress.unified(replace(s, now_ms=3001), Policy(), cfg.costs, cfg.timing, limits)
        self.assertEqual(stale.risk.reason, "stale_or_future_state")
        with self.assertRaises(ValueError):
            stress.unified(s, Policy(), cfg.costs, cfg.timing, replace(limits, gap_points=0))


class ContinuousTests(TestCase):
    setUpClass = classmethod(helpers.ExitStressTests.setUpClass.__func__)
    directory = helpers.ExitStressTests.directory
    start = helpers.ExitStressTests.start
    prepare = helpers.ExitStressTests.prepare
    signed = helpers.ExitStressTests.signed

    def test_drawdown_reduces_size_before_review_and_final_check(self):
        ref, journal = self.start()
        args = self.prepare(ref, journal)
        original = runner.continuous.account

        def limited(now, binding):
            # Inject 3 USD drawdown headroom and margin for two increments.
            return replace(original(now, binding), equity=D(5000), free_margin=D(5000),
                           day_start_equity=D(5000), peak_equity=D(5260))

        with patch.object(runner.continuous, "account", limited):
            result = runner.run(**args)
        self.assertEqual(result["trade"]["units"], "1000")
        self.assertEqual(result["trade"]["stressed_loss_usd"], "0.96")
        review = result["exit_stress"]
        self.assertEqual(review["entry"], review["final"])
        self.assertEqual(review["final"]["stressed_loss_usd"], "1.81")
        self.assertEqual(journal.snapshot().closed_count, 1)
        self.assertFalse(result["trading_authorized"] or result["paper_authorized"])
