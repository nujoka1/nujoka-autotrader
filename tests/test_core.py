import unittest
from decimal import Decimal
from autotrader.core import net_pnl


class NetPnlTests(unittest.TestCase):
    def test_profit_after_cost(self):
        self.assertEqual(net_pnl(Decimal('3'), Decimal('0.25')), Decimal('2.75'))

    def test_loss_after_cost(self):
        self.assertEqual(net_pnl(Decimal('-1'), Decimal('0.25')), Decimal('-1.25'))

    def test_negative_cost_rejected(self):
        with self.assertRaises(ValueError):
            net_pnl(Decimal('1'), Decimal('-1'))

    def test_nonfinite_rejected(self):
        with self.assertRaises(ValueError):
            net_pnl(Decimal('NaN'), Decimal('0'))

    def test_float_rejected(self):
        with self.assertRaises(TypeError):
            net_pnl(1.0, Decimal('0'))
