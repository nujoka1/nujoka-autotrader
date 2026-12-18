import unittest
from dataclasses import replace
from decimal import Decimal as D
from autotrader.cost_accounting import RoundTrip, net_usd

class CostAccountingTests(unittest.TestCase):
    def test_long_and_short_net_costs(self):
        trade = RoundTrip(D("10000"), D("1.1002"), D("1.1012"), D("0.70"), D("-0.30"), 1)
        self.assertEqual(net_usd(trade), D("9"))
        self.assertEqual(net_usd(replace(trade, entry_fill=trade.exit_fill,
                                        exit_fill=trade.entry_fill, direction=-1)), D("9"))

    def test_financing_credit_and_flat_fill(self):
        trade = RoundTrip(D("1000"), D("1.1"), D("1.1"), D("0.10"), D("0.20"), 1)
        self.assertEqual(net_usd(trade), D("0.10"))

    def test_invalid_values_fail_closed(self):
        trade = RoundTrip(D("1000"), D("1.1"), D("1.1"), D("0"), D("0"), 1)
        for changes in ({"units":D("0")}, {"commission_usd":D("-1")},
                        {"exit_fill":D("NaN")}, {"direction":True}):
            with self.assertRaises(ValueError):
                net_usd(replace(trade, **changes))
