import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import asdict
from pathlib import Path
from autotrader.supervisor_health import Clock, Heartbeat
from autotrader.supervisor_runtime import read_clock, publish
from autotrader.supervisor_process import publication_fresh, read_bounded
from autotrader.supervisor_interlock import assess_worker, halt_status
from autotrader.risk_gate import Policy

class SupervisorProcessTests(unittest.TestCase):
    def test_supervisor_death(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            now=read_clock()
            publish(root/"worker.json",asdict(Heartbeat(now,1,now.monotonic_ms,now.utc_ms)))
            proc=subprocess.Popen([sys.executable,"-m","autotrader.supervisor_process",tmp,
                                   "--cycles","100","--interval-ms","100"],
                                  stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            try:
                deadline=time.monotonic()+2
                while not (root/"health.json").exists() and time.monotonic()<deadline:
                    time.sleep(.02)
                self.assertTrue((root/"health.json").exists())
                self.assertTrue(read_bounded(root/"health.json")["health"]["healthy"])
                proc.kill()
                proc.communicate(timeout=5)
                stamp=Clock(**read_bounded(root/"health.json")["clock"])
                deadline=time.monotonic()+7
                while read_clock().monotonic_ms-stamp.monotonic_ms<5000:
                    self.assertLess(time.monotonic(),deadline)
                    time.sleep(.05)
                later=read_clock()
                self.assertGreaterEqual(later.monotonic_ms-stamp.monotonic_ms,5000)
                self.assertFalse(publication_fresh(root/"health.json",later))
                result=assess_worker(root,later,None,Policy())
                self.assertEqual(result.reason,"supervisor_missing_or_stale")
                self.assertFalse(result.allowed)
                self.assertEqual(halt_status(root),"persistent_halt")
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.communicate(timeout=5)

    def test_missing_worker_fault(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            result=subprocess.run([sys.executable,"-m","autotrader.supervisor_process",tmp,
                                   "--cycles","1"],capture_output=True,timeout=10)
            self.assertEqual(result.returncode,1,result.stderr)
            self.assertFalse(read_bounded(root/"health.json")["health"]["healthy"])
            self.assertTrue((root/"faults.sqlite").is_file())
            self.assertEqual(halt_status(root),"persistent_halt")
