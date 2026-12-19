import unittest
import tempfile
import sqlite3
from pathlib import Path
from dataclasses import replace
from decimal import Decimal as D
from unittest.mock import patch
from autotrader.supervisor_health import Clock
from autotrader.supervisor_interlock import halt_status
from autotrader.supervisor_process import read_bounded
from autotrader.stand_down_observations import ObservationStamp, EquityObservation, CostObservation
from autotrader.stand_down_baselines import EquityBaseline, CostBaseline, DAY_MS
from autotrader.stand_down_runtime import monitor_fixture

H="a"*64
T=DAY_MS+10000

class MonitoringRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.clock=Clock("12345678-1234-1234-1234-123456789abc",10000,T)
        self.e=EquityObservation(ObservationStamp("fixture",1,T,T,H),D(100),True,True)
        self.eb=EquityBaseline("fixture",DAY_MS,D(100),D(100),DAY_MS,H)
        self.cb=CostBaseline("fixture",H,D(".0002"),20,T-2000,T-1000,T-1000,H)
        self.costs=tuple(CostObservation(ObservationStamp("fixture",i,T-20+i,T-20+i,H),
                         f"fill{i}",1000,D(".2"),H) for i in range(20))

    def monitor(self,**changes):
        args=dict(directory=self.root,clock=self.clock,equity=self.e,equity_baseline=self.eb,
                  costs=self.costs,cost_baseline=self.cb)
        args.update(changes)
        return monitor_fixture(**args)

    def test_healthy_still_halted(self):
        r=self.monitor()
        self.assertEqual(r.reasons,())
        self.assertTrue(r.halt_persisted)
        self.assertFalse(r.fault_recorded)
        self.assertTrue(r.stand_down_required)
        self.assertFalse(r.trading_authorized)

    def test_simultaneous_faults(self):
        r=self.monitor(equity=replace(self.e,equity_usd=D(98)),
                       costs=tuple(replace(o,cost_usd=D(".4")) for o in self.costs))
        self.assertEqual(r.reasons,("equity:daily_loss","cost:cost_drift"))
        self.assertTrue(r.fault_recorded)
        with sqlite3.connect(self.root/"faults.sqlite") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM faults").fetchone()[0],1)

    def test_repeat_invocation_preserves_first_halt(self):
        self.monitor(equity=replace(self.e,equity_usd=D(98)))
        first=read_bounded(self.root/"halt.json")
        self.assertEqual(first["reason"],"equity:daily_loss")
        r=self.monitor()
        self.assertTrue(r.halt_persisted)
        self.assertFalse(r.trading_authorized)
        self.assertEqual(read_bounded(self.root/"halt.json"),first)

    def test_halt_failure(self):
        with patch("autotrader.stand_down_runtime.persist_halt",side_effect=OSError("disk full")), patch("autotrader.stand_down_runtime.record_fault") as audit:
            r=self.monitor()
            audit.assert_not_called()
        self.assertFalse(r.halt_persisted)
        self.assertIn("halt_persistence_failed",r.reasons)
        self.assertFalse(r.trading_authorized)

    def test_audit_failure_preserves_halt(self):
        with patch("autotrader.stand_down_runtime.record_fault",side_effect=sqlite3.OperationalError("disk full")):
            r=self.monitor(equity=replace(self.e,equity_usd=D(98)))
        self.assertTrue(r.halt_persisted)
        self.assertFalse(r.fault_recorded)
        self.assertIn("fault_record_failed",r.reasons)
        self.assertEqual(halt_status(self.root),"persistent_halt")

    def test_invalid_clock(self):
        r=self.monitor(clock=None)
        self.assertEqual(r.reasons,("invalid_clock",))
        self.assertFalse(r.trading_authorized)

    def test_invalid_existing_halt_preserved(self):
        path=self.root/"halt.json"
        path.write_bytes(b"corrupt")
        r=self.monitor()
        self.assertFalse(r.halt_persisted)
        self.assertEqual(path.read_bytes(),b"corrupt")

    def test_cross_account(self):
        cb=replace(self.cb,account_id="other")
        costs=tuple(replace(o,stamp=replace(o.stamp,account_id="other")) for o in self.costs)
        r=self.monitor(cost_baseline=cb,costs=costs)
        self.assertEqual(r.reasons,("monitoring_account_mismatch",))
        self.assertTrue(r.fault_recorded)
