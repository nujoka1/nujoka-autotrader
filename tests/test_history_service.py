import json
import tempfile
import unittest
from pathlib import Path
from autotrader.history_service import serve,heartbeat

class Stop:
    def __init__(self):
        self.done=False
        self.waits=[]
    def is_set(self):
        return self.done
    def wait(self,seconds):
        self.waits.append(seconds)
        return self.done

class ServiceTests(unittest.TestCase):
    def test_poll_and_shutdown(self):
        stop=Stop()
        states=[]
        counts=iter([1,0])
        def work(emit):
            n=next(counts)
            if not n:
                stop.done=True
            return n
        self.assertEqual(serve(work,stop,lambda s,**d:states.append((s,d))),0)
        self.assertEqual(states[-1],("stopped",{"completed":1,"failures":0}))
    def test_bounded_backoff(self):
        stop=Stop()
        states=[]
        def work(emit):
            raise FileExistsError()
        self.assertEqual(serve(work,stop,lambda s,**d:states.append(s),poll=2,max_backoff=3,max_failures=4),2)
        self.assertEqual(stop.waits,[2,3,3])
        self.assertEqual(states[-1],"blocked")
    def test_integrity_error_not_retried(self):
        stop=Stop()
        states=[]
        def work(emit):
            raise ValueError("hash mismatch")
        with self.assertRaises(ValueError):
            serve(work,stop,lambda s,**d:states.append(s))
        self.assertEqual(states[-1],"failed")
        self.assertFalse(stop.waits)
    def test_health_replacement(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"health.json"
            heartbeat(p,"processing")
            heartbeat(p,"idle",completed=2)
            self.assertEqual(json.loads(p.read_text())["completed"],2)
            self.assertEqual(len(list(Path(d).iterdir())),1)
    def test_invalid_limits(self):
        with self.assertRaises(ValueError):
            serve(None,Stop(),None,poll=0)
