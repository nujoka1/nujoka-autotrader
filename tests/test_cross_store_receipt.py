import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from autotrader.cross_store_receipt import publish_monitoring
from autotrader.supervisor_process import read_bounded
from autotrader.supervisor_runtime import publish
from autotrader.supervisor_interlock import halt_status

class CrossStoreReceiptTests(unittest.TestCase):
    def request(self,root,**changes):
        args=dict(receipt_sha256="a"*64,intent_id="b"*64,
                  config_sha256="c"*64,event_payload=b"fixture",
                  prior_sha256="d"*64,operation_seq=1,
                  append_verified=lambda:"e"*64)
        args.update(changes)
        return publish_monitoring(root,**args)

    def test_append_failure_preserves_pending(self):
        with tempfile.TemporaryDirectory() as root:
            def fail():
                raise OSError("injected append failure")
            with self.assertRaises(OSError):
                self.request(root,append_verified=fail)
            self.assertEqual(read_bounded(Path(root)/"cross-store-monitoring.json")["status"],"pending")
            with self.assertRaises(ValueError):
                self.request(root)
            self.assertEqual(halt_status(root),"persistent_halt")

    def test_completion_failure_preserves_pending(self):
        with tempfile.TemporaryDirectory() as root:
            def fault(path,data):
                if data.get("status")=="complete":
                    raise OSError("injected completion failure")
                publish(path,data)
            with patch("autotrader.cross_store_receipt.publish",side_effect=fault):
                with self.assertRaises(OSError):
                    self.request(root)
            self.assertEqual(read_bounded(Path(root)/"cross-store-monitoring.json")["status"],"pending")
            with self.assertRaises(ValueError):
                self.request(root)

    def test_substitution_and_checkpoint_regression(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(self.request(root),"e"*64)
            path=Path(root)/"cross-store-monitoring.json"
            before=path.read_bytes()
            for changes in ({"receipt_sha256":"f"*64},{"intent_id":"f"*64},
                            {"config_sha256":"f"*64},{"operation_seq":0},
                            {"prior_sha256":"f"*64}):
                args={"prior_sha256":"e"*64}
                args.update(changes)
                with self.subTest(changes=changes),self.assertRaises(ValueError):
                    self.request(root,**args)
                self.assertEqual(path.read_bytes(),before)
            self.assertEqual(self.request(root,prior_sha256="e"*64,operation_seq=2),"e"*64)

    def test_inspection_pending_and_complete(self):
        from autotrader.cross_store_receipt import inspect_monitoring_receipt
        with tempfile.TemporaryDirectory() as root:
            def inspect(current,**changes):
                args=dict(receipt_sha256="a"*64,intent_id="b"*64,
                          config_sha256="c"*64,current_sha256=current,operation_seq=1)
                args.update(changes)
                return inspect_monitoring_receipt(root,**args)
            with self.assertRaises(ValueError):
                inspect("d"*64)
            def fault(path,data):
                if data.get("status")=="complete":
                    raise OSError("injected completion failure")
                publish(path,data)
            with patch("autotrader.cross_store_receipt.publish",side_effect=fault):
                with self.assertRaises(OSError):
                    self.request(root)
            path=Path(root)/"cross-store-monitoring.json"
            before=path.read_bytes()
            self.assertEqual(inspect("d"*64),"pending_prior_consistent")
            self.assertEqual(inspect("e"*64),"pending_state_changed")
            self.assertEqual(path.read_bytes(),before)
            with self.assertRaises(ValueError):
                inspect("e"*64,config_sha256="f"*64)
        with tempfile.TemporaryDirectory() as root:
            self.request(root)
            self.assertEqual(inspect("e"*64),"complete_consistent_halted")
            with self.assertRaises(ValueError):
                inspect("d"*64)
            path=Path(root)/"cross-store-monitoring.json"
            row=read_bounded(path)
            row["trading_authorized"]=True
            publish(path,row)
            with self.assertRaises(ValueError):
                inspect("e"*64)
