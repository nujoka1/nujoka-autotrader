import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from autotrader.processing_lock import lock

class LockTests(unittest.TestCase):
    def test_contention_and_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"writer.lock"
            with lock(p):
                with self.assertRaises(BlockingIOError):
                    with lock(p):
                        pass
            with lock(p):
                self.assertFalse(p.exists())
            self.assertTrue(p.with_name(p.name+".flock").exists())

    def test_legacy_marker_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"writer.lock"
            p.write_text("123")
            with self.assertRaises(FileExistsError):
                with lock(p):
                    pass
            self.assertEqual(p.read_text(),"123")

    def test_sigkill_releases_kernel_lock(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"writer.lock"
            script="from pathlib import Path; from autotrader.processing_lock import lock\nimport sys\nwith lock(Path(sys.argv[1])):\n print('locked',flush=True)\n sys.stdin.read()"
            proc=subprocess.Popen([sys.executable,"-c",script,str(p)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            try:
                self.assertEqual(proc.stdout.readline().strip(),"locked")
                with self.assertRaises(BlockingIOError):
                    with lock(p):
                        pass
                proc.kill()
                proc.wait(timeout=10)
                with lock(p):
                    pass
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=10)
                proc.stdin.close()
                proc.stdout.close()

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"writer.lock"
            target=Path(d)/"target"
            target.write_text("preserve")
            p.with_name(p.name+".flock").symlink_to(target)
            with self.assertRaises(OSError):
                with lock(p):
                    pass
            self.assertEqual(target.read_text(),"preserve")
