import unittest
from decimal import Decimal
from autotrader.quote_state import QuoteState, PartialQuote

class QuoteStateTests(unittest.TestCase):
    def test_partial(self):
        s=QuoteState(1)
        self.assertIsNone(s.update(PartialQuote(1,1000,bid=110000)))
        self.assertEqual(s.update(PartialQuote(1,1001,ask=110002)).ask,Decimal("1.10002"))
    def test_stale(self):
        s=QuoteState(1,10)
        s.update(PartialQuote(1,1000,bid=110000))
        self.assertIsNone(s.update(PartialQuote(1,1011,ask=110002)))
        self.assertIsNotNone(s.update(PartialQuote(1,1012,bid=110001)))
    def test_disconnect_reset(self):
        s=QuoteState(1)
        s.update(PartialQuote(1,1000,bid=110000))
        s.reset()
        self.assertIsNone(s.update(PartialQuote(1,1001,ask=110002)))
    def test_wrong_symbol(self):
        with self.assertRaises(ValueError):
            QuoteState(1).update(PartialQuote(2,1000,bid=1))
    def test_out_of_order(self):
        s=QuoteState(1)
        s.update(PartialQuote(1,1000,bid=1))
        with self.assertRaises(ValueError):
            s.update(PartialQuote(1,999,ask=2))
    def test_crossed_resets(self):
        s=QuoteState(1)
        with self.assertRaises(ValueError):
            s.update(PartialQuote(1,1000,bid=2,ask=1))
        self.assertIsNone(s.update(PartialQuote(1,1001,ask=3)))
