import json
import tempfile
import unittest
from pathlib import Path
from autotrader.service_watchdog import Watchdog

class WatchdogTests(unittest.TestCase):
    def test_progress_timeout(self):
        with tempfile.TemporaryDirectory() as d:
            t=[0]
            sent=[]
            p=Path(d)/"live.json"
            w=Watchdog(p,progress_limit=60,interval=5,clock=lambda:t[0],sender=sent.append)
            self.assertTrue(w.pulse())
            t[0]=59
            self.assertTrue(w.pulse())
            t[0]=60
            self.assertFalse(w.pulse())
            self.assertEqual(sent,["WATCHDOG=1","WATCHDOG=1"])
            self.assertEqual(json.loads(p.read_text())["state"],"progress_timeout")

    def test_progress_resets_age(self):
        with tempfile.TemporaryDirectory() as d:
            t=[0]
            w=Watchdog(Path(d)/"live.json",progress_limit=60,interval=5,clock=lambda:t[0],sender=lambda _:None)
            t[0]=55
            w.progress("processing")
            t[0]=80
            self.assertTrue(w.pulse())

    def test_invalid_limit(self):
        with self.assertRaises(ValueError):
            Watchdog(Path("unused"),progress_limit=10,interval=10)
