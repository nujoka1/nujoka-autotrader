import tempfile
import unittest
from pathlib import Path
from dataclasses import asdict, replace
from decimal import Decimal as D
from autotrader.supervisor_health import Clock
from autotrader.supervisor_runtime import publish
from autotrader.supervisor_interlock import assess_worker, persist_halt
from autotrader.risk_gate import Snapshot, Policy, assess

class SupervisorWorkerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.now=Clock("12345678-1234-1234-1234-123456789abc",10000,1700000000000)
        t=self.now.utc_ms
        self.snapshot=Snapshot(D(10000),D(10000),D(10000),D(10000),
            D("1.10000"),D("1.10002"),D(1000),D(1000),D(100000),
            D(".0333333333"),D(".001"),D(".00015"),t,t,t,
            reconciled=True,demo=True,halted=False,flat=True)
        self.policy=Policy()
        self.payload={"protocol":"supervisor_fixture_v1","clock":asdict(self.now),
            "halted":True,"trading_authorized":False,
            "health":{"healthy":True,"reasons":[],"reconciliation_required":False}}
        publish(self.root/"health.json",self.payload)
        persist_halt(self.root,"startup")

    def check(self,reason,snapshot=None):
        result=assess_worker(self.root,self.now,self.snapshot if snapshot is None else snapshot,self.policy)
        self.assertEqual(result.reason,reason)
        self.assertFalse(result.allowed)
        self.assertFalse(result.trading_authorized)

    def test_eligible_risk_still_halted(self):
        self.assertTrue(assess(self.snapshot,self.policy).allowed)
        self.check("persistent_halt")

    def test_risk_rejections(self):
        for changes,reason in [
            ({"demo":False},"account_gate"),
            ({"quote_ms":self.now.utc_ms-2001},"stale_or_future_state"),
            ({"ask":D("1.10100")},"spread"),
            ({"equity":D(100),"day_start_equity":D(100),"peak_equity":D(100),"free_margin":D(100)},"minimum_exceeds_budget")]:
            with self.subTest(reason=reason):
                self.check("risk:"+reason,replace(self.snapshot,**changes))

    def test_context_mismatch(self):
        self.check("risk_context_mismatch",replace(self.snapshot,now_ms=self.now.utc_ms+1))

    def test_unhealthy_supervisor(self):
        self.payload["health"]={"healthy":False,"reasons":["timeout"],"reconciliation_required":True}
        publish(self.root/"health.json",self.payload)
        self.check("supervisor_unhealthy")

    def test_missing_halt(self):
        (self.root/"halt.json").unlink()
        self.check("missing_or_invalid_halt_state")

    def test_missing_supervisor(self):
        (self.root/"health.json").unlink()
        self.check("supervisor_missing_or_stale")
