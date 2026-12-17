"""Isolated crash tests; never use real historical data or QDM."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from autotrader.process_history import process,publish,lock
from autotrader.history_service import serve
from autotrader.service_watchdog import Watchdog

class FailureInjection(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.raw,self.w,self.c,self.out=[self.root/x for x in ("raw","w","c","out")]
        self.first=date(2016,12,1)
        self.end=date(2017,1,1)

    def crash_at(self,code,*args):
        proc=subprocess.Popen([sys.executable,"-c",code,*map(str,args)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            stdout,stderr=proc.communicate(timeout=15)
            self.assertEqual(proc.returncode,-signal.SIGKILL,stderr)
            return stdout
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate(timeout=10)

    def test_crash_before_report_link(self):
        p=self.out/"report.json"
        self.crash_at("""
import os,signal,sys
from pathlib import Path
from unittest.mock import patch
from autotrader.process_history import publish
with patch('autotrader.process_history.os.link',side_effect=lambda *a:os.kill(os.getpid(),signal.SIGKILL)):
    publish(Path(sys.argv[1]),{"value":1})
""",p)
        self.assertFalse(p.exists())
        self.assertEqual(len(list(self.out.glob(".experiment-*"))),1)
        publish(p,{"value":2})
        self.assertEqual(json.loads(p.read_text()),{"value":2})

    def test_crash_after_report_link(self):
        p=self.out/"report.json"
        self.crash_at("""
import os,signal,sys
from pathlib import Path
from unittest.mock import patch
from autotrader.process_history import publish
original=os.link
def crash(*args):
    original(*args)
    os.kill(os.getpid(),signal.SIGKILL)
with patch('autotrader.process_history.os.link',side_effect=crash):
    publish(Path(sys.argv[1]),{"value":1})
""",p)
        self.assertEqual(json.loads(p.read_text()),{"value":1})
        with self.assertRaises(FileExistsError):
            publish(p,{"value":2})
        self.assertEqual(json.loads(p.read_text()),{"value":1})

    def test_crash_holding_all_processing_locks(self):
        self.crash_at("""
import os,signal,sys
from pathlib import Path
from contextlib import ExitStack
from autotrader.process_history import lock
with ExitStack() as stack:
    for path in sys.argv[1:]:
        stack.enter_context(lock(Path(path)))
    os.kill(os.getpid(),signal.SIGKILL)
""",self.w/".warehouse.lock",self.c/".candle.lock",self.out/".processing.lock")
        self.assertEqual(process(self.first,self.end,self.raw,self.w,self.c,self.out,utc_confirmed=True),0)

    def test_disk_reserve_stops_before_conversion(self):
        folder=self.raw/"2016/12"
        folder.mkdir(parents=True)
        (folder/"manifest.json").write_text("{}")
        with patch("autotrader.process_history.shutil.disk_usage",return_value=type("Usage",(),{"free":99*1024**3})()),patch("autotrader.process_history.convert") as convert:
            with self.assertRaisesRegex(RuntimeError,"disk reserve"):
                process(self.first,self.end,self.raw,self.w,self.c,self.out,utc_confirmed=True)
            convert.assert_not_called()
        self.assertFalse((self.out/"2016-12.json").exists())

    def test_shutdown_at_batch_boundary(self):
        stop=threading.Event()
        states=[]
        def work(emit):
            emit({"status":"published"})
            stop.set()
            return 1
        self.assertEqual(serve(work,stop,lambda s,**d:states.append((s,d))),0)
        self.assertEqual(states[-1][0],"stopped")
        self.assertEqual(states[-1][1]["completed"],1)

    def test_watchdog_notification_stops_on_timeout(self):
        clock=[0]
        messages=[]
        w=Watchdog(self.out/"live.json",progress_limit=60,interval=5,clock=lambda:clock[0],sender=messages.append)
        self.assertTrue(w.pulse())
        clock[0]=61
        self.assertFalse(w.pulse())
        self.assertEqual(messages,["WATCHDOG=1"])
        self.assertEqual(json.loads(w.path.read_text())["state"],"progress_timeout")
