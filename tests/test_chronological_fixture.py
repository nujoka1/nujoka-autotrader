import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from test_risk_integration import inputs,NOW
from autotrader.chronological_fixture import start_fixture
from autotrader.fixture_execution_store import FixtureStore
from autotrader.risk_receipt import record_admission

class ChronologicalFixtureTests(unittest.TestCase):
    def test_admitted_restart(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            args=inputs()
            with FixtureStore(path) as store:
                result=start_fixture(store,NOW,side=1,**args)
                self.assertIsNotNone(result.intent)
                self.assertEqual(result.receipt_sha256,record_admission(NOW,**args).sha256)
                self.assertEqual(store.state().intent,result.intent)
                self.assertFalse(result.trading_authorized)
                self.assertFalse(result.flatten_authorized)
                with self.assertRaises(ValueError):
                    start_fixture(store,NOW,side=1,**args)
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(store.state().intent,result.intent)
                self.assertTrue(store.state().halted)
    def test_denied_no_intent(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            args=inputs()
            args["snapshot"]=replace(args["snapshot"],halted=True)
            with FixtureStore(path) as store:
                result=start_fixture(store,NOW,side=1,**args)
                self.assertIsNone(result.intent)
                self.assertIsNone(store.state())
                self.assertFalse(result.trading_authorized)
                self.assertFalse(result.flatten_authorized)
            with FixtureStore(path,recover=True) as store:
                self.assertIsNone(store.state())

    def test_receipt_corruption_and_deletion(self):
        for sql in ("DELETE FROM fixture_receipt",
                    "UPDATE fixture_receipt SET payload=X'00'",
                    "UPDATE fixture_receipt SET sha256='invalid'"):
            with self.subTest(sql=sql), tempfile.TemporaryDirectory() as root:
                path=Path(root)/"fixture.db"
                with FixtureStore(path) as store:
                    start_fixture(store,NOW,side=1,**inputs())
                    store.db.execute(sql)
                with self.assertRaises(ValueError):
                    FixtureStore(path,recover=True)
    def test_receipt_transaction_rollback(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                store.db.execute("CREATE TRIGGER fail_intent BEFORE UPDATE OF state ON fixture_execution_v1 BEGIN SELECT RAISE(ABORT,'injected'); END")
                with self.assertRaises(sqlite3.IntegrityError):
                    start_fixture(store,NOW,side=1,**inputs())
                self.assertIsNone(store.state())
                self.assertEqual(store.db.execute("SELECT count(*) FROM fixture_receipt").fetchone()[0],0)

    def test_chronological_restart_and_regression(self):
        from autotrader.chronological_fixture import AvailableEvent,apply_sequence
        from autotrader.execution_events import ExecutionEvent
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                start=start_fixture(store,NOW,side=1,**inputs())
                event=ExecutionEvent("fill",start.intent.intent_id,"fill",1)
                self.assertEqual(apply_sequence(store,start,(AvailableEvent(NOW+2,event),),asof_ms=NOW+2),
                                 ((NOW+2,"fill","applied"),))
                self.assertEqual(apply_sequence(store,start,(AvailableEvent(NOW+2,event),),asof_ms=NOW+2)[0][2],"duplicate")
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(store.state().filled,1)
                self.assertTrue(store.state().halted)
                late=ExecutionEvent("late",start.intent.intent_id,"fill",1)
                with self.assertRaises(ValueError):
                    apply_sequence(store,start,(AvailableEvent(NOW+1,late),),asof_ms=NOW+3)
                with self.assertRaises(ValueError):
                    apply_sequence(store,start,(AvailableEvent(NOW+4,late),),asof_ms=NOW+3)
                with self.assertRaises(ValueError):
                    store.apply(late)
                self.assertEqual(store.state().filled,1)
    def test_availability_corruption(self):
        from autotrader.chronological_fixture import AvailableEvent,apply_sequence
        from autotrader.execution_events import ExecutionEvent
        for sql in ("DELETE FROM fixture_availability",
                    "UPDATE fixture_availability SET outcome='duplicate'",
                    "UPDATE fixture_availability SET available_ms=0"):
            with self.subTest(sql=sql), tempfile.TemporaryDirectory() as root:
                path=Path(root)/"fixture.db"
                with FixtureStore(path) as store:
                    start=start_fixture(store,NOW,side=1,**inputs())
                    event=ExecutionEvent("fill",start.intent.intent_id,"fill",1)
                    apply_sequence(store,start,(AvailableEvent(NOW+1,event),),asof_ms=NOW+1)
                    store.db.execute(sql)
                with self.assertRaises(ValueError):
                    FixtureStore(path,recover=True)
    def test_chronological_conflict(self):
        from autotrader.chronological_fixture import AvailableEvent,apply_sequence
        from autotrader.execution_events import ExecutionEvent
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                start=start_fixture(store,NOW,side=1,**inputs())
                first=ExecutionEvent("fill",start.intent.intent_id,"fill",1)
                conflict=replace(first,units=2)
                outcomes=apply_sequence(store,start,(AvailableEvent(NOW+1,first),AvailableEvent(NOW+2,conflict)),asof_ms=NOW+2)
                self.assertEqual(tuple(x[2] for x in outcomes),("applied","conflict_halted"))
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(store.state().filled,1)
                self.assertTrue(store.state().halted)

    def test_cross_stream_reconciliation_and_late_fill(self):
        from autotrader.chronological_fixture import AvailableEvent,apply_sequence,reconcile_inventory
        from autotrader.execution_events import ExecutionEvent
        from autotrader.fixture_reconciliation import FlatObservation
        from autotrader.gross_reconciliation import GrossObservation
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                start=start_fixture(store,NOW,side=1,**inputs())
                iid=start.intent.intent_id
                unknown=ExecutionEvent("unknown",iid,"unknown")
                apply_sequence(store,start,(AvailableEvent(NOW+10,unknown),),asof_ms=NOW+10)
                gross=GrossObservation(FlatObservation("gross",iid,NOW+20,0,0,True),0,0,True)
                self.assertEqual(reconcile_inventory(store,start,gross,available_ms=NOW+20,asof_ms=NOW+20),"synthetic_gross_flat_consistent")
                self.assertTrue(store.fresh_gross_flat(NOW+20))
                late=ExecutionEvent("late",iid,"fill",1)
                with self.assertRaises(ValueError):
                    apply_sequence(store,start,(AvailableEvent(NOW+15,late),),asof_ms=NOW+25)
                self.assertEqual(store.state().filled,0)
            with FixtureStore(path,recover=True) as store:
                self.assertTrue(store.fresh_gross_flat(NOW+20))
                apply_sequence(store,start,(AvailableEvent(NOW+30,late),),asof_ms=NOW+30)
                self.assertFalse(store.fresh_gross_flat(NOW+30))
                old=GrossObservation(FlatObservation("old",iid,NOW+25,0,0,True),0,0,True)
                with self.assertRaises(ValueError):
                    reconcile_inventory(store,start,old,available_ms=NOW+25,asof_ms=NOW+30)
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(store.state().filled,1)
                self.assertFalse(store.fresh_gross_flat(NOW+30))
                self.assertTrue(store.state().halted)

    def test_unified_operation_corruption(self):
        from autotrader.chronological_fixture import AvailableEvent,apply_sequence,reconcile_inventory
        from autotrader.execution_events import ExecutionEvent
        from autotrader.fixture_reconciliation import FlatObservation
        from autotrader.gross_reconciliation import GrossObservation
        for sql in ("DELETE FROM fixture_operations WHERE seq=2",
                    "UPDATE fixture_operations SET event_seq=0 WHERE seq=2",
                    "UPDATE fixture_operations SET outcome='duplicate' WHERE seq=2",
                    "UPDATE fixture_operations SET available_ms=0 WHERE seq=2"):
            with self.subTest(sql=sql), tempfile.TemporaryDirectory() as root:
                path=Path(root)/"fixture.db"
                with FixtureStore(path) as store:
                    start=start_fixture(store,NOW,side=1,**inputs())
                    iid=start.intent.intent_id
                    apply_sequence(store,start,(AvailableEvent(NOW+1,ExecutionEvent("unknown",iid,"unknown")),),asof_ms=NOW+1)
                    gross=GrossObservation(FlatObservation("gross",iid,NOW+1,0,0,True),0,0,True)
                    reconcile_inventory(store,start,gross,available_ms=NOW+1,asof_ms=NOW+1)
                    self.assertEqual(store.db.execute("SELECT seq,kind FROM fixture_operations ORDER BY seq").fetchall(),[(1,"execution"),(2,"gross")])
                    store.db.execute(sql)
                with self.assertRaises(ValueError):
                    FixtureStore(path,recover=True)

    def test_unified_operation_atomic_rollback(self):
        import sqlite3
        from autotrader.chronological_fixture import AvailableEvent,apply_sequence
        from autotrader.execution_events import ExecutionEvent
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                start=start_fixture(store,NOW,side=1,**inputs())
                store.db.execute("CREATE TRIGGER abort_operation BEFORE INSERT ON fixture_operations BEGIN SELECT RAISE(ABORT,'fixture fault'); END")
                event=ExecutionEvent("fill",start.intent.intent_id,"fill",1)
                with self.assertRaises(sqlite3.IntegrityError):
                    apply_sequence(store,start,(AvailableEvent(NOW+1,event),),asof_ms=NOW+1)
                self.assertEqual(store.state().filled,0)
                for table in ("fixture_events","fixture_availability","fixture_operations"):
                    self.assertEqual(store.db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0],0)
                store.db.execute("DROP TRIGGER abort_operation")
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(store.state().filled,0)
                self.assertTrue(store.state().halted)

    def test_fixture_supervisor_missing_worker_and_restart(self):
        from autotrader.chronological_fixture import AvailableEvent,apply_sequence,assess_fixture_safety
        from autotrader.execution_events import ExecutionEvent
        from autotrader.supervisor_health import Clock
        from autotrader.supervisor_interlock import halt_status
        from autotrader.safety_journal import validate_snapshot
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"fixture.db"
            args=inputs()
            now=Clock("12345678-1234-1234-1234-123456789abc",NOW+1,NOW+1)
            with FixtureStore(path) as store:
                start=start_fixture(store,NOW,side=1,**args)
                apply_sequence(store,start,(AvailableEvent(NOW+1,ExecutionEvent("fill",start.intent.intent_id,"fill",1)),),asof_ms=NOW+1)
                result=assess_fixture_safety(root,store,start,now,args["snapshot"],args["risk_policy"])
                self.assertIsNone(result.failed_component)
                self.assertEqual(result.worker_reason,"supervisor_missing_or_stale")
                self.assertTrue(result.reconciliation_required)
                self.assertFalse(result.drift_qualified)
                self.assertFalse(result.trading_authorized)
                self.assertFalse(result.flatten_authorized)
                self.assertEqual(halt_status(root),"persistent_halt")
                self.assertEqual(validate_snapshot(root)[0],1)
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(store.state().filled,1)
                self.assertTrue(store.state().halted)
                result=assess_fixture_safety(root,store,start,now,args["snapshot"],args["risk_policy"])
                self.assertTrue(result.reconciliation_required)
                self.assertFalse(result.trading_authorized)
                self.assertEqual(validate_snapshot(root)[0],2)
                with self.assertRaises(ValueError):
                    assess_fixture_safety(root,store,start,Clock(now.boot,NOW,NOW),args["snapshot"],args["risk_policy"])

    def test_fixture_supervisor_feed_and_quote_faults(self):
        from dataclasses import asdict
        from autotrader.chronological_fixture import assess_fixture_safety
        from autotrader.supervisor_health import Clock,Heartbeat,assess
        from autotrader.supervisor_runtime import publish
        from autotrader.supervisor_interlock import halt_status
        from autotrader.safety_journal import validate_snapshot
        from decimal import Decimal
        for scenario,feed_age,quote_age,expected in (
                ("frozen",120000,0,"supervisor_unhealthy"),
                ("stale",0,3001,"supervisor_unhealthy"),
                ("crossed",0,0,"risk:invalid_limits")):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as root:
                args=inputs()
                stamp=NOW+120001
                now=Clock("12345678-1234-1234-1234-123456789abc",stamp,stamp)
                heartbeat=Heartbeat(now,1,stamp-feed_age,stamp-quote_age)
                health=assess(now,heartbeat)
                publish(Path(root)/"health.json",{"protocol":"supervisor_fixture_v1","clock":asdict(now),"health":asdict(health),"halted":True,"trading_authorized":False})
                snapshot=replace(args["snapshot"],now_ms=stamp,quote_ms=stamp,account_ms=stamp)
                if scenario=="crossed":
                    snapshot=replace(snapshot,bid=snapshot.ask+Decimal(".00001"))
                with FixtureStore(Path(root)/"fixture.db") as store:
                    start=start_fixture(store,NOW,side=1,**args)
                    result=assess_fixture_safety(root,store,start,now,snapshot,args["risk_policy"])
                    self.assertEqual(result.worker_reason,expected)
                    self.assertTrue(result.reconciliation_required)
                    self.assertFalse(result.trading_authorized)
                    self.assertFalse(result.flatten_authorized)
                    self.assertEqual(halt_status(root),"persistent_halt")
                    self.assertEqual(validate_snapshot(root)[0],1)

    def test_fixture_monitoring_equity_and_cost(self):
        import sqlite3,json
        from decimal import Decimal as D
        from autotrader.chronological_fixture import record_fixture_monitoring
        from autotrader.monitoring_contract import MonitoringConfig
        from autotrader.monitoring_event import MonitoringEvent
        from autotrader.monitoring_store import initialize,recover
        from autotrader.stand_down_baselines import EquityBaseline,CostBaseline,DAY_MS
        from autotrader.stand_down_observations import ObservationStamp,EquityObservation,CostObservation
        from autotrader.supervisor_interlock import halt_status
        with tempfile.TemporaryDirectory() as root:
            args=inputs()
            day=NOW//DAY_MS*DAY_MS
            h="a"*64
            config=MonitoringConfig(args["risk_policy"],EquityBaseline("fixture",day,D(100),D(100),day,h),
                CostBaseline("fixture",h,D(".0002"),20,day-DAY_MS,day-1,day,h))
            initialize(root,config)
            path=Path(root)/"fixture.db"
            with FixtureStore(path) as store:
                start=start_fixture(store,NOW,side=1,**args)
                for seq,value in ((1,110),(2,98)):
                    stamp=NOW+seq
                    event=MonitoringEvent(EquityObservation(ObservationStamp("fixture",seq,stamp,stamp,h),D(value),True,True),stamp)
                    state,status=record_fixture_monitoring(root,store,start,config,event,asof_ms=stamp)
                    self.assertEqual(status,"appended")
                self.assertEqual(state.baseline.peak_equity,D(110))
                for seq in range(1,21):
                    stamp=NOW+2+seq
                    event=MonitoringEvent(CostObservation(ObservationStamp("fixture",seq,stamp,stamp,h),"cost-"+str(seq),1000,D(".4"),h),stamp)
                    state,status=record_fixture_monitoring(root,store,start,config,event,asof_ms=stamp)
                with sqlite3.connect(Path(root)/"monitoring.sqlite") as db:
                    diagnostics=[json.loads(row[0]) for row in db.execute("SELECT assessment FROM monitoring_events ORDER BY ordinal")]
                self.assertEqual(diagnostics[1]["status"],"breached")
                self.assertEqual(diagnostics[-1]["status"],"cost_breach")
                self.assertEqual(halt_status(root),"persistent_halt")
            with FixtureStore(path,recover=True) as store:
                self.assertEqual(recover(root,config),(state,"recovered_halted"))
                from autotrader.monitoring_store import recover_checkpoint
                for count in (0,1,2,21,22):
                    prior,current=recover_checkpoint(root,config,count)
                    self.assertEqual(prior.event_count,count)
                    self.assertEqual(current,state)
                for count in (-1,True,23,10001):
                    with self.assertRaises(ValueError):
                        recover_checkpoint(root,config,count)
                self.assertTrue(store.state().halted)

    def test_actual_monitoring_interruption_recovery(self):
        from unittest.mock import patch
        from decimal import Decimal as D
        from autotrader.chronological_fixture import record_fixture_monitoring,inspect_fixture_monitoring
        from autotrader.monitoring_contract import MonitoringConfig
        from autotrader.monitoring_event import MonitoringEvent
        from autotrader.monitoring_store import initialize,recover
        from autotrader.stand_down_baselines import EquityBaseline,CostBaseline,DAY_MS
        from autotrader.stand_down_observations import ObservationStamp,EquityObservation
        from autotrader.supervisor_runtime import publish
        from autotrader.supervisor_interlock import halt_status
        for stage in ("before_append","after_append","complete"):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as root:
                args=inputs()
                day=NOW//DAY_MS*DAY_MS
                h="a"*64
                config=MonitoringConfig(args["risk_policy"],EquityBaseline("fixture",day,D(100),D(100),day,h),
                    CostBaseline("fixture",h,D(".0002"),20,day-DAY_MS,day-1,day,h))
                initialize(root,config)
                initial,_=recover(root,config)
                path=Path(root)/"fixture.db"
                stamp=NOW+1
                event=MonitoringEvent(EquityObservation(ObservationStamp("fixture",1,stamp,stamp,h),D(98),True,True),stamp)
                with FixtureStore(path) as store:
                    start=start_fixture(store,NOW,side=1,**args)
                    if stage=="before_append":
                        with patch("autotrader.monitoring_store.append",side_effect=OSError("injected append failure")):
                            with self.assertRaises(OSError):
                                record_fixture_monitoring(root,store,start,config,event,asof_ms=stamp)
                    elif stage=="after_append":
                        def fault(target,data):
                            if data.get("status")=="complete":
                                raise OSError("injected completion failure")
                            publish(target,data)
                        with patch("autotrader.cross_store_receipt.publish",side_effect=fault):
                            with self.assertRaises(OSError):
                                record_fixture_monitoring(root,store,start,config,event,asof_ms=stamp)
                    else:
                        record_fixture_monitoring(root,store,start,config,event,asof_ms=stamp)
                receipt=Path(root)/"cross-store-monitoring.json"
                before=receipt.read_bytes()
                with FixtureStore(path,recover=True) as store:
                    actual,_=recover(root,config)
                    self.assertEqual(actual==initial,stage=="before_append")
                    expected={"before_append":"pending_prior_consistent","after_append":"pending_state_changed","complete":"complete_consistent_halted"}[stage]
                    self.assertEqual(inspect_fixture_monitoring(root,store,start,config),expected)
                    self.assertEqual(receipt.read_bytes(),before)
                    if stage!="complete":
                        with self.assertRaises(ValueError):
                            record_fixture_monitoring(root,store,start,config,event,asof_ms=stamp)
                    self.assertTrue(store.state().halted)
                    self.assertEqual(halt_status(root),"persistent_halt")
