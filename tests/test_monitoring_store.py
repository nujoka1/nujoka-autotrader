import sqlite3
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal as D
from dataclasses import replace
from autotrader.monitoring_contract import MonitoringConfig
from autotrader.monitoring_event import MonitoringEvent, decode_event
from autotrader.monitoring_store import initialize, append, recover
from autotrader.monitoring_recovery import assess_recovery
from autotrader.risk_gate import Policy
from autotrader.stand_down_baselines import EquityBaseline, CostBaseline, DAY_MS
from autotrader.stand_down_observations import ObservationStamp, EquityObservation, CostObservation

H="a"*64
T=DAY_MS+1000

class MonitoringStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.config=MonitoringConfig(Policy(),EquityBaseline("fixture",DAY_MS,D(100),D(100),DAY_MS,H),
            CostBaseline("fixture",H,D(".0002"),20,0,DAY_MS-1,DAY_MS,H))
        initialize(self.root,self.config)

    def equity(self,seq,value,when=None):
        when=T+seq if when is None else when
        return MonitoringEvent(EquityObservation(ObservationStamp("fixture",seq,when,when,H),D(value),True,True),when)

    def cost(self,seq,identity):
        return MonitoringEvent(CostObservation(ObservationStamp("fixture",seq,T+seq,T+seq,H),identity,1000,D(".4"),H),T+seq)

    def test_roundtrip(self):
        for event in (self.equity(1,110),self.cost(1,"a")):
            self.assertEqual(decode_event(event.canonical()),event)

    def test_restart_peak(self):
        append(self.root,self.config,self.equity(1,110))
        state,_=append(self.root,self.config,self.equity(2,103))
        self.assertEqual(recover(self.root,self.config),(state,"recovered_halted"))
        self.assertEqual(state.baseline.peak_equity,D(110))
        self.assertFalse(assess_recovery(self.root,self.config).trading_authorized)

    def test_duplicate_and_conflict(self):
        event=self.equity(1,100)
        state,_=append(self.root,self.config,event)
        self.assertEqual(append(self.root,self.config,event),(state,"duplicate"))
        with self.assertRaises(ValueError):
            append(self.root,self.config,self.equity(1,101))
        self.assertEqual(recover(self.root,self.config)[0],state)

    def test_nonadjacent_execution_reuse(self):
        append(self.root,self.config,self.cost(1,"a"))
        state,_=append(self.root,self.config,self.cost(2,"b"))
        with self.assertRaises(ValueError):
            append(self.root,self.config,self.cost(3,"a"))
        self.assertEqual(recover(self.root,self.config)[0],state)

    def test_rollover(self):
        append(self.root,self.config,self.equity(1,110))
        state,_=append(self.root,self.config,self.equity(2,105,2*DAY_MS))
        self.assertEqual(state.baseline.day_start_equity,D(105))
        self.assertEqual(state.baseline.peak_equity,D(110))
        self.assertEqual(recover(self.root,self.config)[0],state)

    def test_assessment_corruption(self):
        append(self.root,self.config,self.equity(1,100))
        with sqlite3.connect(self.root/"monitoring.sqlite") as db:
            db.execute("UPDATE monitoring_events SET assessment=?",(b"{}",))
        self.assertEqual(assess_recovery(self.root,self.config).status,"unavailable_or_invalid")

    def test_missing_halt(self):
        (self.root/"halt.json").unlink()
        self.assertEqual(assess_recovery(self.root,self.config).status,"unavailable_or_invalid")

    def test_no_reinitialize(self):
        with self.assertRaises(FileExistsError):
            initialize(self.root,self.config)

    def test_policy_mismatch(self):
        other=replace(self.config,policy=replace(self.config.policy,max_age_ms=1000))
        self.assertEqual(assess_recovery(self.root,other).status,"unavailable_or_invalid")


    def test_cost_thresholds(self):
        from autotrader.monitoring_cost_window import assess_window
        for value,status in ((".399999","coverage_unproven"),(".4","cost_breach"),(".400001","cost_breach")):
            events=tuple(replace(e,observation=replace(e.observation,cost_usd=D(value)))
                         for e in (self.cost(i,str(i)) for i in range(1,21)))
            self.assertEqual(assess_window(self.config,events,T+20).status,status)
        self.assertEqual(assess_window(self.config,(self.cost(1,"a"),),T+1).status,"insufficient_samples")

    def test_atomic_rollback(self):
        from unittest.mock import patch
        from autotrader.monitoring_contract import MonitoringState
        state,_=append(self.root,self.config,self.equity(1,100))
        original=MonitoringState.canonical
        def fail_on_new_state(obj):
            if obj.event_count==2:
                raise OSError("injected checkpoint encoding failure")
            return original(obj)
        with patch.object(MonitoringState,"canonical",fail_on_new_state):
            with self.assertRaises(OSError):
                append(self.root,self.config,self.equity(2,101))
        self.assertEqual(recover(self.root,self.config)[0],state)
        with sqlite3.connect(self.root/"monitoring.sqlite") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM monitoring_events").fetchone(),(1,))

    def test_independent_process_recovery(self):
        import subprocess
        import sys
        state,_=append(self.root,self.config,self.equity(1,110))
        script="""
import sys
from decimal import Decimal as D
from autotrader.monitoring_contract import MonitoringConfig
from autotrader.monitoring_store import recover
from autotrader.risk_gate import Policy
from autotrader.stand_down_baselines import EquityBaseline, CostBaseline, DAY_MS
H="a"*64
config=MonitoringConfig(Policy(),EquityBaseline("fixture",DAY_MS,D(100),D(100),DAY_MS,H),
    CostBaseline("fixture",H,D(".0002"),20,0,DAY_MS-1,DAY_MS,H))
state,status=recover(sys.argv[1],config)
print(status,state.sha256)
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.root)],capture_output=True,text=True,timeout=20,check=True)
        self.assertEqual(result.stdout.strip(),"recovered_halted "+state.sha256)


    def test_forced_termination(self):
        import subprocess
        import sys
        state,_=append(self.root,self.config,self.equity(1,110))
        script="""
import os, signal, sqlite3, sys
from pathlib import Path
from autotrader.processing_lock import lock
root=Path(sys.argv[1])
with lock(root/"monitoring-owner"):
    db=sqlite3.connect(root/"monitoring.sqlite")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("BEGIN IMMEDIATE")
    db.execute("UPDATE monitoring_control SET state=? WHERE id=1",(b"interrupted",))
    os.kill(os.getpid(),signal.SIGKILL)
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.root)],capture_output=True,timeout=20)
        self.assertEqual(result.returncode,-9,result.stderr)
        self.assertEqual(recover(self.root,self.config)[0],state)

    def test_owner_conflict(self):
        from autotrader.processing_lock import lock
        with lock(self.root/"monitoring-owner"):
            self.assertEqual(assess_recovery(self.root,self.config).status,"unavailable_or_invalid")
        self.assertEqual(assess_recovery(self.root,self.config).status,"consistent_halted")

    def test_storage_bound(self):
        with (self.root/"monitoring.sqlite").open("r+b") as f:
            f.truncate(128*1024*1024+1)
        self.assertEqual(assess_recovery(self.root,self.config).status,"unavailable_or_invalid")

    def test_event_capacity(self):
        from autotrader.monitoring_contract import MonitoringState
        state=MonitoringState.initial(self.config)
        with self.assertRaises(ValueError):
            replace(state,event_count=10001,equity_sequence=10001)
