import unittest
from dataclasses import replace
from decimal import Decimal as D, localcontext
from autotrader.risk_gate import Policy
from autotrader.stand_down_baselines import EquityBaseline, CostBaseline, DAY_MS
from autotrader.stand_down_observations import amount, ObservationStamp, EquityObservation
from autotrader.monitoring_contract import MonitoringConfig, MonitoringState
from autotrader.monitoring_decode import decode_state
from autotrader.monitoring_transition import advance_equity

H="a"*64
T=DAY_MS+1000

class MonitoringContractTests(unittest.TestCase):
    def setUp(self):
        self.config=MonitoringConfig(Policy(),EquityBaseline("fixture",DAY_MS,D(100),D(100),DAY_MS,H),
            CostBaseline("fixture",H,D(".0002"),20,0,DAY_MS-1,DAY_MS,H))
        self.state=MonitoringState.initial(self.config)

    def observation(self,seq,equity):
        return EquityObservation(ObservationStamp("fixture",seq,T+seq,T+seq,H),D(equity),True,True)

    def test_roundtrip(self):
        self.assertEqual(decode_state(self.state.canonical(),self.config),self.state)

    def test_decimal_context(self):
        with localcontext() as ctx:
            ctx.prec=3
            with self.assertRaises(ValueError):
                amount(D("1000000000000.01"))
            amount(D("1000000000000"))
            self.assertEqual(decode_state(self.state.canonical(),self.config),self.state)

    def test_malformed(self):
        raw=self.state.canonical()
        for bad in (raw+b" ",b"\xff",b'{"x":1,"x":2}',b'{"x":NaN}',b" "*8193,
                    raw.replace(b'"halted":true',b'"halted":false'),
                    raw.replace(b'"trading_authorized":false',b'"trading_authorized":true')):
            with self.subTest(bad=bad[:80]),self.assertRaises(ValueError):
                decode_state(bad,self.config)

    def test_configuration_mismatch(self):
        other=replace(self.config,policy=replace(self.config.policy,max_age_ms=1000))
        with self.assertRaises(ValueError):
            decode_state(self.state.canonical(),other)

    def test_peak_retention(self):
        first=self.observation(1,110)
        second=self.observation(2,103)
        state,_=advance_equity(self.config,self.state,first,T+1)
        state,result=advance_equity(self.config,state,second,T+2,previous=first)
        self.assertEqual(state.baseline.peak_equity,D(110))
        self.assertIn("drawdown",result.reasons)
        self.assertEqual(state.event_count,2)
        self.assertEqual(decode_state(state.canonical(),self.config),state)

    def test_sequence_gap(self):
        first=self.observation(1,100)
        state,_=advance_equity(self.config,self.state,first,T+1)
        with self.assertRaises(ValueError):
            advance_equity(self.config,state,self.observation(3,100),T+3,previous=first)

    def test_baseline_replacement(self):
        state=replace(self.state,baseline=replace(self.state.baseline,day_start_equity=D(99)))
        with self.assertRaises(ValueError):
            advance_equity(self.config,state,self.observation(1,100),T+1)

    def test_missing_checkpoint(self):
        first=self.observation(1,100)
        state,_=advance_equity(self.config,self.state,first,T+1)
        with self.assertRaises(ValueError):
            advance_equity(self.config,state,self.observation(2,100),T+2)

    def test_account_mismatch(self):
        with self.assertRaises(ValueError):
            replace(self.config,cost=replace(self.config.cost,account_id="other"))
