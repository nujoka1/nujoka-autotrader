import errno
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from autotrader import holdout_preflight as h


STATUS = """Name: test
CapInh: 0000000000000000
CapPrm: 0000000000000000
CapEff: 0000000000000000
CapBnd: 0000000000000000
CapAmb: 0000000000000000
NoNewPrivs: 1
"""


class HoldoutContextTests(unittest.TestCase):
    def verify(self, status=STATUS, uid=1001, gid=1001, uids=(1001,)*3,
               gids=(1001,)*3, groups=(1001,)):
        h.verify_context(uid, gid, uids, gids, groups, status)

    def test_nonprivileged_context(self):
        self.verify()

    def test_root_saved_uid_and_extra_groups_fail_closed(self):
        for kwargs in ({"uid": 0}, {"gid": 0}, {"uids": (1001,1001,0)},
                       {"gids": (1001,1001,0)}, {"groups": (1001,27)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.verify(**kwargs)

    def test_each_capability_set_rejected(self):
        for field in h.CAPABILITY_FIELDS:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify(STATUS.replace(field+": 0000000000000000", field+": 1"))

    def test_unknown_missing_duplicate_or_disabled_status_rejected(self):
        for status in (STATUS.replace("NoNewPrivs: 1", "NoNewPrivs: 0"),
                       STATUS.replace("CapEff: 0000000000000000\n", ""),
                       STATUS+"CapEff: 0\n",
                       STATUS.replace("CapEff: 0000000000000000", "CapEff: -0")):
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.verify(status)


class HoldoutCanaryTests(unittest.TestCase):
    def setUp(self):
        self.path = Path("/synthetic-test-root") / h.CANARY

    def test_only_permission_denials_accepted(self):
        for code in (errno.EACCES, errno.EPERM):
            with self.subTest(code=code), patch.object(os, "open", side_effect=OSError(code, "fixture")):
                h.verify_denied_canary(self.path)
        for code in (errno.ENOENT, errno.ELOOP, errno.EIO):
            with self.subTest(code=code), patch.object(os, "open", side_effect=OSError(code, "fixture")):
                with self.assertRaises(ValueError):
                    h.verify_denied_canary(self.path)

    def test_accessible_restricted_canary_fails_without_reading_contents(self):
        with patch.object(os, "open", return_value=41), patch.object(os, "close") as close, patch.object(
                os, "read", side_effect=AssertionError("canary bytes must not be read")):
            with self.assertRaises(ValueError):
                h.verify_denied_canary(self.path)
            close.assert_called_once_with(41)

    def test_noncanary_input_rejected_before_open(self):
        with patch.object(os,"open",side_effect=AssertionError("unexpected open")):
            for path in (Path("relative")/h.CANARY, Path("/any/manifest.json"), Path("/a/../b")/h.CANARY):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    h.verify_denied_canary(path)

    def test_positive_canary_is_operator_owned_nonwritable_regular_file(self):
        parent = SimpleNamespace(st_mode=stat.S_IFDIR|0o755,st_uid=0)
        marker = SimpleNamespace(st_mode=stat.S_IFREG|0o644,st_uid=0,st_nlink=1,st_size=0)
        with patch.object(Path,"resolve",return_value=self.path), patch.object(Path,"stat",return_value=parent), patch.object(
                os,"access",return_value=False), patch.object(os,"open",return_value=42), patch.object(
                os,"fstat",return_value=marker), patch.object(os,"close") as close:
            h.verify_development_canary(self.path)
            close.assert_called_once_with(42)

    def test_writable_parent_and_symlink_rejected_before_open(self):
        parent=SimpleNamespace(st_mode=stat.S_IFDIR|0o777,st_uid=0)
        with patch.object(Path,"resolve",return_value=self.path), patch.object(Path,"stat",return_value=parent), patch.object(
                os,"open",side_effect=AssertionError("unexpected open")):
            with self.assertRaises(ValueError):
                h.verify_development_canary(self.path)
        with patch.object(Path,"resolve",return_value=Path("/other")/h.CANARY), patch.object(
                os,"open",side_effect=AssertionError("unexpected open")):
            with self.assertRaises(ValueError):
                h.verify_development_canary(self.path)
    
    def test_writable_linked_and_nonregular_positive_canary_rejected(self):
        parent=SimpleNamespace(st_mode=stat.S_IFDIR|0o755,st_uid=0)
        for mode,uid,links in ((stat.S_IFREG|0o666,0,1),(stat.S_IFREG|0o644,1001,1),
                               (stat.S_IFREG|0o644,0,2),(stat.S_IFIFO|0o644,0,1)):
            marker=SimpleNamespace(st_mode=mode,st_uid=uid,st_nlink=links,st_size=0)
            with self.subTest(marker=marker), patch.object(Path,"resolve",return_value=self.path), patch.object(
                    Path,"stat",return_value=parent), patch.object(os,"access",return_value=False), patch.object(
                    os,"open",return_value=42), patch.object(os,"fstat",return_value=marker), patch.object(os,"close"):
                with self.assertRaises(ValueError):
                    h.verify_development_canary(self.path)

    @unittest.skipIf(os.geteuid()==0,"requires a non-root CI process for DAC permission fixture")
    def test_actual_kernel_permission_denial_on_synthetic_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"private"
            root.mkdir()
            marker=root/h.CANARY
            marker.touch()
            root.chmod(0o000)
            try:
                h.verify_denied_canary(marker)
            finally:
                root.chmod(0o700)
            with self.assertRaises(ValueError):
                h.verify_denied_canary(marker)


class QualificationTests(unittest.TestCase):
    def test_qualification_is_not_authorization(self):
        with patch.object(h,"current_context"), patch.object(h,"verify_development_canary") as positive, patch.object(
                h,"verify_denied_canary") as negative:
            report=h.qualify()
        positive.assert_called_once_with(h.DEVELOPMENT/h.CANARY)
        self.assertEqual([call.args[0] for call in negative.call_args_list],
                         [h.RESTRICTED/h.CANARY,h.LEGACY/h.CANARY])
        self.assertFalse(report["research_authorized"])
        self.assertFalse(report["research_service_isolation_verified"])
        self.assertFalse(report["historical_holdout_untouched_verified"])
        self.assertFalse(report["trading_authorized"])

    def test_main_fails_closed_no_positive_or_negative_probes_after_identity_error(self):
        with patch.object(h,"current_context",side_effect=ValueError("fixture")), patch.object(
                h,"verify_development_canary",side_effect=AssertionError("unexpected probe")), patch.object(
                h,"verify_denied_canary",side_effect=AssertionError("unexpected probe")), patch("builtins.print") as output:
            self.assertEqual(h.main(),1)
            report=json.loads(output.call_args.args[0])
            self.assertFalse(report["passed"])
            self.assertFalse(report["research_authorized"])


class QualificationUnitTests(unittest.TestCase):
    def test_unit_is_standalone_qualification_not_a_research_runner(self):
        from configparser import ConfigParser
        path=Path(__file__).resolve().parents[1]/"deploy/systemd/nujoka-holdout-qualification.service"
        parser=ConfigParser(interpolation=None)
        parser.read(path)
        self.assertEqual(set(parser.sections()),{"Unit","Service"})
        service=parser["Service"]
        self.assertEqual(service["Type"],"oneshot")
        self.assertEqual(service["User"],h.RESEARCH_USER)
        self.assertEqual(service["Group"],h.RESEARCH_USER)
        self.assertEqual(service["ExecStart"],
            "/opt/nujoka-autotrader/.venv/bin/python -I /opt/nujoka-autotrader/autotrader/holdout_preflight.py")
        self.assertEqual({key for key in service if key.startswith("exec")},{"execstart"})
        for key,value in (("NoNewPrivileges","yes"),("CapabilityBoundingSet",""),
                          ("AmbientCapabilities",""),("ProtectSystem","strict"),
                          ("ProtectHome","yes"),("PrivateNetwork","yes"),
                          ("PrivateDevices","yes"),("RestrictSUIDSGID","yes"),
                          ("RestrictNamespaces","yes")):
            self.assertEqual(service[key],value)
