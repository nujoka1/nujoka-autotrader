import unittest
from dataclasses import replace
from decimal import Decimal as D
from datetime import timedelta
from test_decision_integration import sources, candidate, POLICY, T0, BASE
from test_risk_admission_capital import snapshot
from autotrader.candidate_risk import CandidateRisk
from autotrader.market_conditions import TimedQuote
from autotrader.risk_gate import Policy
from autotrader.risk_admission import admit_fixture, assess_research_decision
from autotrader.risk_receipt import record_admission, _encode

NOW = T0+210

def inputs():
    contract = CandidateRisk("a", "a"*64, 100, 15)
    evidence = replace(candidate(), config_sha256=contract.config_sha256)
    s = replace(snapshot(10000,10), bid=D("1.09999"), ask=D("1.10001"),
                now_ms=NOW, quote_ms=NOW, account_ms=NOW)
    return dict(sources(), evidence=(evidence,), opportunity_policy=POLICY,
                snapshot=s, risk_policy=Policy(), contract=contract,
                quote=TimedQuote(NOW,NOW,NOW,109999,110001))

class RiskIntegrationTests(unittest.TestCase):
    def test_positive_and_legacy_denial(self):
        args=inputs()
        r=admit_fixture(NOW,**args)
        self.assertTrue(r.risk.allowed)
        self.assertEqual(r.candidate_id,"a")
        self.assertFalse(r.trading_authorized)
        self.assertFalse(assess_research_decision(r.research_decision,args["snapshot"],args["risk_policy"]).risk.allowed)

    def test_mismatches(self):
        for field,value in (("bid",D("1.10099")),("quote_ms",NOW-1),
                            ("stop_distance",D(".002")),("extra_cost_per_unit",D(".00016")),
                            ("now_ms",NOW-1),("halted",True)):
            with self.subTest(field=field):
                args=inputs()
                args["snapshot"]=replace(args["snapshot"],**{field:value})
                r=admit_fixture(NOW,**args)
                self.assertFalse(r.risk.allowed)
                self.assertEqual(r.risk.units,0)

    def test_same_spread_shift(self):
        args=inputs()
        args["snapshot"]=replace(args["snapshot"],bid=D("1.10099"),ask=D("1.10101"))
        self.assertEqual(admit_fixture(NOW,**args).risk.reason,"quote_identity_mismatch")

    def test_receipt_future_exclusion_and_integrity(self):
        args=inputs()
        a=record_admission(NOW,**args)
        args=inputs()
        args["evidence"] += (replace(candidate("future"),available_at=BASE+timedelta(days=1)),)
        b=record_admission(NOW,**args)
        self.assertEqual(a,b)
        self.assertTrue(a.verify_integrity())
        self.assertFalse(replace(a,payload=a.payload+b" ").verify_integrity())
        self.assertFalse(a.trading_authorized)

    def test_decimal_encoding(self):
        self.assertEqual(_encode([D("100.00"),D("-0")]),_encode([D("1e2"),D("0")]))
