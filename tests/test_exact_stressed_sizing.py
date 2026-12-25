"""Regression and independent rational-oracle tests; synthetic inputs only."""
from dataclasses import replace
from decimal import Decimal as D, localcontext, ROUND_UP
from fractions import Fraction as F
import unittest

from autotrader.cost_accounting import RoundTrip, net_usd
from autotrader.risk_gate import Snapshot, Policy, assess
from autotrader.sizing import size_units
from autotrader.stressed_sizing import CostEnvelope, assess_stressed


def snapshot(equity="10000"):
    e=D(equity)
    return Snapshot(e,e,e,e,D("1.10000"),D("1.10002"),D(1000),D(1000),D(100000),
                    D(".0333333333"),D(".001"),D(".00015"),10000,10000,10000,
                    True,True,False,True)


def envelope(**changes):
    return replace(CostEnvelope(2,3,8,2,4,5,20,D(".10"),D(".05")),**changes)


def stress(s,p=Policy(),c=None,**context):
    return assess_stressed(s,p,envelope() if c is None else c,
                           **({"symbol":"EURUSD","account_currency":"USD"}|context))


class ExactSizingTests(unittest.TestCase):
    def test_size_units_near_grid_boundary_does_not_round_up(self):
        args=(D("999.99999999999999999999999999"),D(".01"),D(".01"),D(0),
              D(1000),D(1000),D(10000))
        self.assertEqual(size_units(*args),D(0))
        self.assertEqual(size_units(D(1000),*args[1:]),D(1000))

    def test_exact_risk_budget_boundary_defect(self):
        e=D("3999.99999999999999999999999999")
        s=replace(snapshot(),equity=e,day_start_equity=e,peak_equity=e,
                  free_margin=e,bid=D(1),ask=D(1),stop_distance=D(".01"),
                  extra_cost_per_unit=D(0))
        self.assertFalse(assess(s).allowed)
        self.assertEqual(assess(replace(s,equity=D(4000),day_start_equity=D(4000),
                                        peak_equity=D(4000),free_margin=D(4000))).units,D(1000))

    def test_exact_margin_grid_boundary(self):
        e=D("1999.99999999999999999999999999")
        s=replace(snapshot(),equity=e,day_start_equity=e,peak_equity=e,free_margin=e,
                  bid=D(1),ask=D(1),margin_rate=D(1))
        self.assertEqual(assess(s).reason,"minimum_exceeds_budget")

    def test_loss_buffer_boundary_not_rounded_up(self):
        e=D("9909.99999999999999999999999999")
        s=replace(snapshot(),equity=e,free_margin=e,bid=D(1),ask=D(1),
                  stop_distance=D(".01"),extra_cost_per_unit=D(0))
        self.assertFalse(assess(s).allowed)

    def test_ambient_decimal_context_does_not_change_gate_or_size(self):
        s=snapshot()
        p=Policy(max_leverage=D(3))
        baseline=assess(s,p)
        self.assertTrue(baseline.allowed)
        args=(D(10000),D(".0025"),D(".001"),D(".00015"),D(1000),D(1000),D(10000))
        units=size_units(*args)
        with localcontext() as ctx:
            ctx.prec=2
            ctx.rounding=ROUND_UP
            self.assertEqual(assess(s,p),baseline)
            self.assertEqual(size_units(*args),units)

    def test_repeating_margin_is_conservative_and_within_exact_budget(self):
        s=snapshot()
        p=Policy(max_leverage=D(3))
        r=assess(s,p)
        self.assertTrue(r.allowed)
        actual=F(r.units)*F(s.ask)*max(F(s.margin_rate),1/F(p.max_leverage))
        self.assertGreaterEqual(F(r.estimated_margin),actual)
        self.assertLessEqual(F(r.estimated_margin),F(s.free_margin)*(1-F(p.margin_reserve_fraction)))
        self.assertLess(F(r.estimated_margin)-actual,F(1,10**18))

    def test_invalid_decimal_exponent_rejects_before_large_integer_conversion(self):
        s=replace(snapshot(),equity=D("1e999999"))
        self.assertEqual(assess(s).reason,"invalid_numeric")
        with self.assertRaises(ValueError):
            size_units(D("1e999999"),D(".01"),D(".001"),D(0),D(1000),D(1000),D(10000))

    def test_nontrivial_unit_grid_floors_without_rounding(self):
        self.assertEqual(size_units(D(100),D(".01"),D(".3"),D(0),
                                    D(".25"),D(".5"),D(5)),D("3.25"))
        self.assertEqual(size_units(D(100),D(".01"),D(".3"),D(0),
                                    D(".25"),D("3.3"),D(5)),D(0))

    def test_round_trip_exact_with_low_precision_and_signed_financing(self):
        t=RoundTrip(D(10000),D("1.10002"),D("1.10123"),D(".71"),D("-.22"),1)
        expected=(F(t.exit_fill)-F(t.entry_fill))*F(t.units)-F(t.commission_usd)+F(t.financing_usd)
        with localcontext() as c:
            c.prec=2
            self.assertEqual(F(net_usd(t)),expected)
            other=replace(t,direction=-1,entry_fill=t.exit_fill,exit_fill=t.entry_fill)
            self.assertEqual(net_usd(t),net_usd(other))


class StressSizingTests(unittest.TestCase):
    def test_explicit_base_and_stress_components_no_double_spread(self):
        s=snapshot()
        c=envelope()
        r=stress(s,c=c)
        self.assertTrue(r.risk.allowed)
        self.assertFalse(r.trading_authorized)
        self.assertFalse(r.research_accepted)
        self.assertEqual(r.baseline_extra_per_unit,D(".00015"))
        self.assertEqual(r.additive_stress_per_unit,D(".00029"))
        self.assertEqual(r.fixed_debit_usd,D(".15"))
        expected=F(r.risk.units)*(F(s.stop_distance)+F(s.ask)-F(s.bid)
                                  +F(".00015")+F(".00029"))+F(".15")
        self.assertEqual(F(r.stressed_loss_usd),expected)

    def test_stress_cannot_enlarge_size_against_nominal_gate(self):
        for capital in (100,500,1000,5000,10000):
            for gap in (0,20,100,1000):
                with self.subTest(capital=capital,gap=gap):
                    s=snapshot(capital)
                    r=stress(s,c=envelope(stop_gap_points=gap))
                    base=assess(s)
                    self.assertLessEqual(r.risk.units,base.units)
                    self.assertFalse(r.trading_authorized)

    def test_fixed_fees_can_prevent_minimum_even_when_nominal_allowed(self):
        s=snapshot("5000")
        self.assertTrue(assess(s).allowed)
        r=stress(s,c=envelope(fixed_commission_usd=D("12.50")))
        self.assertFalse(r.risk.allowed)
        self.assertIsNone(r.stressed_loss_usd)
        self.assertEqual(r.risk.reason,"minimum_exceeds_budget")

    def test_fixed_fee_margin_is_reserved_conservatively(self):
        s=replace(snapshot(),bid=D(1),ask=D(1),free_margin=D(2001),
                  margin_rate=D(1))
        self.assertTrue(assess(s).allowed)
        r=stress(s,c=envelope(fixed_commission_usd=D("2")))
        self.assertFalse(r.risk.allowed)

    def test_missing_cost_binding_and_unsupported_currency_deny(self):
        for result,reason in (
            (stress(replace(snapshot(),extra_cost_per_unit=D(0))),"cost_contract_mismatch"),
            (stress(snapshot(),account_currency="EUR"),"unsupported_symbol_or_currency"),
            (stress(snapshot(),symbol="XAUUSD"),"unsupported_symbol_or_currency"),
            (stress(snapshot(),c=object()),"invalid_stress_contract"),
        ):
            self.assertFalse(result.risk.allowed)
            self.assertEqual(result.risk.reason,reason)

    def test_no_negative_or_noninteger_stress_or_fee_credits(self):
        for changes in ({"stop_gap_points":-1},{"commission_points":True},
                        {"extra_slippage_points":100001},{"fixed_financing_usd":D("-.01")},
                        {"fixed_commission_usd":D("NaN")}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                envelope(**changes)

    def test_existing_flags_spread_and_clock_policies_still_deny(self):
        for s,reason in (
            (replace(snapshot(),demo=False),"account_gate"),
            (replace(snapshot(),flat=False),"account_gate"),
            (replace(snapshot(),quote_ms=7999),"stale_or_future_state"),
            (replace(snapshot(),ask=D("1.10031")),"spread"),
        ):
            self.assertEqual(stress(s).risk.reason,reason)

    def test_independent_discrete_grid_oracle_on_five_capital_sizes(self):
        for capital in (100,500,1000,5000,10000):
            for leverage in (1,3):
                for gap in (0,40,500):
                    s=snapshot(capital)
                    p=Policy(max_leverage=D(leverage))
                    c=envelope(stop_gap_points=gap)
                    r=stress(s,p,c)
                    # Independent exhaustive grid check against explicit bounds.
                    loss_per=F(s.stop_distance)+F(s.ask)-F(s.bid)+F(
                        2+3+8+2+4+5+gap,100000)
                    fixed=F(".15")
                    budget=min(F(s.equity)*F(p.risk_fraction),
                               F(s.equity)-F(s.day_start_equity)*(1-F(p.daily_loss_fraction)),
                               F(s.equity)-F(s.peak_equity)*(1-F(p.drawdown_fraction)))
                    margin_limit=(F(s.free_margin)-fixed)*(1-F(p.margin_reserve_fraction))
                    valid=[u for u in range(1000,10001,1000)
                           if F(u)*loss_per+fixed<=budget
                           and F(u)*F(s.ask)*max(F(s.margin_rate),1/F(p.max_leverage))<=margin_limit
                           and F(u)*F(s.ask)<=(F(s.equity)-fixed)*F(p.max_leverage)]
                    self.assertEqual(r.risk.units,D(max(valid,default=0)),
                                     (capital,leverage,gap,r))
                    if r.risk.allowed:
                        self.assertEqual(F(r.stressed_loss_usd),F(r.risk.units)*loss_per+fixed)
