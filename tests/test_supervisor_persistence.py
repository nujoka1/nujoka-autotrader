import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from dataclasses import asdict
from autotrader.supervisor_health import Clock, Health
from autotrader.supervisor_runtime import publish
from autotrader.supervisor_process import read_bounded, publication_fresh
from autotrader.supervisor_interlock import persist_halt, halt_status, assess_admission
from autotrader.supervisor_faults import record_fault

class SupervisorPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.now=Clock("12345678-1234-1234-1234-123456789abc",10000,1700000000000)

    def test_atomic_replace_failure(self):
        path=self.root/"health.json"
        publish(path,{"old":True})
        with patch("autotrader.supervisor_runtime.os.replace",side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                publish(path,{"new":True})
        self.assertEqual(read_bounded(path),{"old":True})
        self.assertEqual(list(self.root.glob(".supervisor-*")),[])

    def test_bounded_and_symlink(self):
        path=self.root/"data"
        path.write_bytes(b"x"*8193)
        with self.assertRaises(ValueError):
            read_bounded(path)
        alias=self.root/"alias"
        alias.symlink_to(path)
        with self.assertRaises(OSError):
            read_bounded(alias)
        with self.assertRaises(ValueError):
            publish(path,{"x":"x"*8192})

    def test_first_halt_preserved(self):
        persist_halt(self.root,"first")
        persist_halt(self.root,"second")
        self.assertEqual(read_bounded(self.root/"halt.json")["reason"],"first")
        self.assertEqual(halt_status(self.root),"persistent_halt")
        self.assertFalse(assess_admission(self.root,self.now).allowed)

    def test_missing_corrupt_and_modified_halt(self):
        path=self.root/"halt.json"
        self.assertFalse(assess_admission(self.root,self.now).allowed)
        for raw in (b"bad",b'{"halted":false}',b'[]'):
            path.write_bytes(raw)
            self.assertEqual(halt_status(self.root),"missing_or_invalid_halt_state")
            with self.assertRaises(ValueError):
                persist_halt(self.root,"replacement")
            self.assertEqual(path.read_bytes(),raw)
            self.assertFalse(assess_admission(self.root,self.now).trading_authorized)

    def test_publication_deadline(self):
        path=self.root/"health.json"
        publish(path,{"protocol":"supervisor_fixture_v1","clock":asdict(self.now),
                      "halted":True,"trading_authorized":False})
        for delta in (4999,5000):
            now=Clock(self.now.boot,self.now.monotonic_ms+delta,self.now.utc_ms+delta)
            self.assertEqual(publication_fresh(path,now),delta<5000)

    def test_fault_history(self):
        for reason in ("timeout","clock"):
            record_fault(self.root,self.now,Health(False,(reason,),True))
        with closing(sqlite3.connect(self.root/"faults.sqlite")) as db:
            rows=db.execute("SELECT reasons,reconcile FROM faults ORDER BY seq").fetchall()
        self.assertEqual([(json.loads(r),v) for r,v in rows],[ (["timeout"],1),(["clock"],1)])

    def test_fault_write_failure(self):
        persist_halt(self.root,"startup")
        with patch("autotrader.supervisor_faults.sqlite3.connect",side_effect=sqlite3.OperationalError("injected")):
            with self.assertRaises(sqlite3.OperationalError):
                record_fault(self.root,self.now,Health(False,("timeout",),True))
        self.assertEqual(halt_status(self.root),"persistent_halt")

    def test_strict_json(self):
        path=self.root/"data"
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}',b'{"a":Infinity}',b"["*2000+b"]"*2000):
            with self.subTest(raw=raw[:20]):
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    read_bounded(path)

    def test_public_fault_directory(self):
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            record_fault(self.root,self.now,Health(False,("timeout",),True))

    def test_fault_database_symlink(self):
        target=self.root/"target"
        target.write_bytes(b"preserve")
        (self.root/"faults.sqlite").symlink_to(target)
        with self.assertRaises(OSError):
            record_fault(self.root,self.now,Health(False,("timeout",),True))
        self.assertEqual(target.read_bytes(),b"preserve")

    def test_unexpected_fault_schema(self):
        path=self.root/"faults.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE faults(seq INTEGER PRIMARY KEY)")
            db.commit()
        path.chmod(0o600)
        with self.assertRaises(ValueError):
            record_fault(self.root,self.now,Health(False,("timeout",),True))

    def test_nesting_limit(self):
        path=self.root/"data"
        path.write_bytes(b"["*16+b"0"+b"]"*16)
        expected=0
        for _ in range(16):
            expected=[expected]
        self.assertEqual(read_bounded(path),expected)
        path.write_bytes(b"["*17+b"0"+b"]"*17)
        with self.assertRaises(ValueError):
            read_bounded(path)

    def test_quoted_brackets_and_escapes(self):
        path=self.root/"data"
        payload={"value":'['*100+'"'+'\\'+'{'*100}
        publish(path,payload)
        self.assertEqual(read_bounded(path),payload)
