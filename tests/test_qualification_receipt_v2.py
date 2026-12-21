"""Synthetic receipt tests: real source audit, isolated parity doubles, real CI pipeline."""
import hashlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from autotrader import candle_store as candles, data_qualification as q
from autotrader import qualification_receipt_v2 as r, warehouse
from autotrader.qdm_bulk import validate

FIRST, LAST = date(2017, 3, 1), date(2017, 3, 31)


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def encode(value):
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return payload, hashlib.sha256(payload).hexdigest()


class Fixture:
    def __init__(self, root):
        self.roots = tuple(root/k/"2017"/"03" for k in ("raw","reference","calendar","parquet","candles"))
        self.raw, self.ref, self.cal, self.w, self.c = self.roots
        for p in self.roots[:3]:
            p.mkdir(parents=True)
        self.args = (*self.roots, FIRST, LAST)
        raw = self.raw/"ticks.csv"
        raw.write_text("DateTime,Bid,Ask,Volume\n"
                       "20170301 00:00:00.000,1.00001,1.00002,1\n"
                       "20170301 00:00:00.001,1.00002,1.00004,2\n"
                       "20170301 00:15:00.000,1.00003,1.00004,3\n", encoding="utf-8")
        write_json(self.raw/"manifest.json", {"start":str(FIRST),"end_inclusive":str(LAST),
                   "validation":validate(raw,FIRST,LAST)})
        ref = self.ref/"ticks-utc.csv"
        ref.write_text(",".join(q.REFERENCE_HEADER)+"\n"
                       "2017-03-01T00:00:00.000Z,100001,100002,1\n"
                       "2017-03-01T00:00:00.001Z,100002,100004,2\n"
                       "2017-03-01T00:15:00.000Z,100003,100004,3\n", encoding="utf-8")
        write_json(self.ref/"manifest.json", {"schema":q.REFERENCE_SCHEMA,"provider":q.PROVIDER,
                   "start":str(FIRST),"end_inclusive":str(LAST),"timezone":"UTC",
                   "price_scale":100000,"rows":3,"sha256":warehouse.sha(ref)})
        self.calendar()

    def calendar(self, *, gap=False):
        # UTC zone and explicitly invented windows. Only the first and 15th
        # minutes are open; the optional extra open minute is deliberately missing.
        times=["2017-03-01T00:00:00", "2017-03-01T00:02:00" if gap else "2017-03-01T00:01:00",
               "2017-03-01T00:15:00","2017-03-01T00:16:00","2017-04-01T00:00:00"]
        windows=[dict(start_utc=a+".000Z",end_utc=b+".000Z",local_start=a+"+00:00",
                      local_end=b+"+00:00",state="open" if i%2==0 else "closed",
                      reason="session" if i%2==0 else "other_documented_closure")
                 for i,(a,b) in enumerate(zip(times,times[1:]))]
        write_json(self.cal/"calendar.json",dict(schema=q.CALENDAR_SCHEMA,provider=q.PROVIDER,
                   start=str(FIRST),end_inclusive=str(LAST),local_zone="UTC",windows=windows))

    def placeholder_transforms(self):
        # Explicit test doubles only. These are intentionally not Parquet/candle
        # artifacts; real publication and validation are in the integration class.
        for root, names in ((self.w,("manifest.json","ticks.parquet")),
                            (self.c,("manifest.json",*r.CANDLE_NAMES))):
            root.mkdir(parents=True)
            for name in names:
                (root/name).write_text("placeholder "+name, encoding="utf-8")

    def parity_double(self, *args):
        paths = r._paths(*self.args)
        return {"protocol":"warehouse_candle_parity_v1","start":str(FIRST),
                "end_inclusive":str(LAST),"ticks":3,"candle_rows":{k:1 for k in r.CANDLE_NAMES},
                "fingerprints":{k:warehouse.sha(paths[k]) for k in r.PARITY_KEYS},
                "raw_parquet_row_parity":True,"candle_row_parity":True,
                "source_clock_independently_verified":False,"calendar_reconciled":False,
                "research_accepted":False,"trading_authorized":False}

    def publish_real(self):
        with patch("autotrader.warehouse.shutil.disk_usage",
                   return_value=type("Usage",(),{"free":200*1024**3})()):
            warehouse.convert(self.raw,self.w,FIRST,LAST,True)
        candles.build(self.w,self.c,FIRST,LAST)


class ReceiptUnitTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.f=Fixture(Path(tmp.name))
        self.f.placeholder_transforms()
        self.impl={"python":"test Python","pyarrow_distribution":"test double",
                   "source_sha256":{name:"a"*64 for name in r.IMPLEMENTATION_FILES}}
        impl=patch.object(r,"_implementation",return_value=self.impl)
        parity=patch.object(r.warehouse_parity,"audit_month",side_effect=self.f.parity_double)
        self.i=impl.start()
        self.p=parity.start()
        self.addCleanup(impl.stop)
        self.addCleanup(parity.stop)

    def issue(self):
        return r.issue_synthetic_receipt(*self.f.args)

    def verify(self,payload,digest):
        return r.verify_synthetic_receipt(payload,digest,*self.f.args)

    def test_deterministic_content_bound_receipt_and_no_authority(self):
        payload,digest=self.issue()
        self.assertEqual((payload,digest),self.issue())
        self.assertIsNone(self.verify(payload,digest))
        doc=json.loads(payload)
        self.assertEqual(doc["status"],"synthetic_diagnostics_bound")
        self.assertEqual(set(doc["artifact_sha256"]),r.ARTIFACT_KEYS)
        self.assertEqual(len(doc["artifact_sha256"]),29)
        for key in ("independent_source_authenticated","timezone_qualified","calendar_reconciled",
                    "research_accepted","trading_authorized"):
            self.assertIs(doc[key],False)
        self.assertTrue(doc["transformation_diagnostics"]["candle_row_parity"])
        self.assertEqual(doc["artifact_sha256"]["raw_csv"],doc["source_diagnostics"]["fingerprints"]["raw_csv"])

    def test_receipt_fingerprint_and_noncanonical_bytes_rejected_before_io(self):
        payload,digest=self.issue()
        for data,pin in ((payload+b" ",digest), (payload+b" ",hashlib.sha256(payload+b" ").hexdigest()),
                         (b'{"a":1,"a":2}',hashlib.sha256(b'{"a":1,"a":2}').hexdigest())):
            with self.subTest(data=data[:25]),patch.object(r,"_paths") as paths,self.assertRaises(ValueError):
                self.verify(data,pin)
            paths.assert_not_called()

    def test_forged_authority_flags_rejected_even_with_new_digest(self):
        payload,_=self.issue()
        for section,key in ((None,"research_accepted"),(None,"trading_authorized"),
                            ("source_diagnostics","timezone_qualified"),
                            ("transformation_diagnostics","calendar_reconciled")):
            doc=json.loads(payload)
            (doc if section is None else doc[section])[key]=True
            with self.subTest(section=section,key=key),patch.object(r,"_paths") as paths,self.assertRaises(ValueError):
                self.verify(*encode(doc))
            paths.assert_not_called()

    def test_wrong_month_and_malformed_evidence_rejected_before_io(self):
        payload,_=self.issue()
        for edit in (lambda d:d.update(start="2017-04-01"),
                     lambda d:d["artifact_sha256"].pop("15_mid.csv"),
                     lambda d:d["source_diagnostics"].update(ticks=True),
                     lambda d:d["transformation_diagnostics"]["candle_rows"].update({"15_mid.csv":0})):
            doc=json.loads(payload)
            edit(doc)
            with patch.object(r,"_paths") as paths,self.assertRaises(ValueError):
                self.verify(*encode(doc))
            paths.assert_not_called()

    def test_valid_shape_forged_diagnostic_fails_exact_replay(self):
        payload,_=self.issue()
        doc=json.loads(payload)
        doc["source_diagnostics"]["max_gap_ms"]+=1
        with self.assertRaisesRegex(ValueError,"receipt replay mismatch"):
            self.verify(*encode(doc))

    def test_stale_artifacts_rejected_before_audit_even_if_manifest_rewritten(self):
        payload,digest=self.issue()
        path=self.f.w/"ticks.parquet"
        path.write_text("new content",encoding="utf-8")
        write_json(self.f.w/"manifest.json",{"parquet_sha256":warehouse.sha(path)})
        self.p.reset_mock()
        with patch.object(q,"qualify_synthetic_month") as source_audit,self.assertRaisesRegex(ValueError,"snapshot changed"):
            self.verify(payload,digest)
        self.p.assert_not_called()
        source_audit.assert_not_called()

    def test_implementation_change_rejects_before_artifact_hashes(self):
        payload,digest=self.issue()
        self.i.return_value=self.impl|{"python":"different Python"}
        with patch.object(r,"_snapshot") as snapshot,self.assertRaisesRegex(ValueError,"implementation identity changed"):
            self.verify(payload,digest)
        snapshot.assert_not_called()

    def test_source_quarantine_never_issues_receipt_or_runs_transform(self):
        self.f.calendar(gap=True)
        with self.assertRaisesRegex(ValueError,"quarantine review required"):
            self.issue()
        self.p.assert_not_called()

    def test_mismatched_cross_audit_raw_hash_rejected(self):
        def wrong(*args):
            result=self.f.parity_double(*args)
            result["fingerprints"]["raw_csv"]="b"*64
            return result
        self.p.side_effect=wrong
        with self.assertRaisesRegex(ValueError,"same artifact snapshot"):
            self.issue()

    def test_artifact_mutated_between_audits_rejected(self):
        def mutate(*args):
            result=self.f.parity_double(*args)
            (self.f.cal/"calendar.json").write_text("changed after source audit")
            return result
        self.p.side_effect=mutate
        with self.assertRaisesRegex(ValueError,"changed during audit"):
            self.issue()

    def test_implementation_mutation_during_audit_is_rejected(self):
        self.i.side_effect=[self.impl,self.impl|{"python":"changed"}]
        with self.assertRaisesRegex(ValueError,"changed during audit"):
            self.issue()

    def test_non_synthetic_marker_refused_before_payload_hashes(self):
        doc=read_json(self.f.ref/"manifest.json")
        doc["provider"]="not-a-synthetic-provider"
        write_json(self.f.ref/"manifest.json",doc)
        with patch.object(r,"_snapshot") as hashes,self.assertRaisesRegex(ValueError,"explicit synthetic"):
            self.issue()
        hashes.assert_not_called()

    def test_cross_role_alias_and_restricted_month_fail_before_metadata(self):
        with patch.object(q,"_metadata") as read:
            with self.assertRaisesRegex(ValueError,"all five receipt roots must be separate"):
                r.issue_synthetic_receipt(self.f.raw,self.f.raw,self.f.cal,self.f.w,self.f.c,FIRST,LAST)
            with self.assertRaises(ValueError):
                r.issue_synthetic_receipt(*self.f.roots,date(2025,1,1),date(2025,1,31))
        read.assert_not_called()

    def test_symlink_refused_before_metadata(self):
        target=self.f.c/"15_mid.csv"
        target.unlink()
        target.symlink_to(self.f.c/"1_mid.csv")
        with patch.object(q,"_metadata") as read,self.assertRaisesRegex(ValueError,"alias or symlink"):
            self.issue()
        read.assert_not_called()


    def test_missing_artifact_preflight_does_not_read_metadata(self):
        (self.f.c/"15_mid.csv").unlink()
        with patch.object(q,"_metadata") as read,self.assertRaises(FileNotFoundError):
            self.issue()
        read.assert_not_called()

    def test_hardlink_refused_before_metadata(self):
        target=self.f.c/"15_mid.csv"
        target.unlink()
        os.link(self.f.c/"1_mid.csv",target)
        with patch.object(q,"_metadata") as read,self.assertRaisesRegex(ValueError,"single-link"):
            self.issue()
        read.assert_not_called()

    def test_missing_inclusive_end_rejected_before_payload_access(self):
        with patch.object(q,"_metadata") as read,self.assertRaisesRegex(ValueError,"explicit inclusive"):
            r.issue_synthetic_receipt(*self.f.roots,FIRST,None)
        read.assert_not_called()


class ReceiptImplementationTests(unittest.TestCase):
    def test_actual_named_source_fingerprints(self):
        with patch.object(r,"version",return_value="dependency-test-double"):
            actual=r._implementation()
        self.assertEqual(set(actual["source_sha256"]),set(r.IMPLEMENTATION_FILES))
        self.assertEqual(actual["source_sha256"]["qualification_receipt_v2.py"],warehouse.sha(Path(r.__file__)))
        self.assertEqual(actual["source_sha256"]["price_units.py"],warehouse.sha(Path(r.__file__).parent/"price_units.py"))


class ReceiptIntegrationTests(unittest.TestCase):
    def setUp(self):
        try:
            import pyarrow  # noqa: F401
        except ImportError:
            if os.environ.get("REQUIRE_WAREHOUSE")=="1":
                self.fail("required warehouse integration dependency unavailable")
            self.skipTest("optional PyArrow unavailable")
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.f=Fixture(Path(tmp.name))
        self.f.publish_real()

    def test_real_synthetic_pipeline_receipt_replays_without_writes(self):
        paths=r._paths(*self.f.args)
        before={k:warehouse.sha(v) for k,v in paths.items()}
        payload,digest=r.issue_synthetic_receipt(*self.f.args)
        self.assertIsNone(r.verify_synthetic_receipt(payload,digest,*self.f.args))
        doc=json.loads(payload)
        self.assertEqual(doc["artifact_sha256"],before)
        self.assertEqual(doc["transformation_diagnostics"]["candle_rows"]["15_mid.csv"],2)
        self.assertIs(doc["research_accepted"],False)
        self.assertEqual({k:warehouse.sha(v) for k,v in paths.items()},before)

    def test_tampered_candle_even_with_updated_manifest_cannot_issue_fresh_receipt(self):
        path=self.f.c/"15_mid.csv"
        lines=path.read_text().splitlines()
        values=lines[1].split(",")
        values[1]=str(int(values[1])+1)
        lines[1]=",".join(values)
        path.write_text("\n".join(lines)+"\n")
        cm=read_json(self.f.c/"manifest.json")
        cm["outputs"][path.name]=warehouse.sha(path)
        write_json(self.f.c/"manifest.json",cm)
        with self.assertRaisesRegex(ValueError,"candle row parity mismatch"):
            r.issue_synthetic_receipt(*self.f.args)

    def test_stale_receipt_after_calendar_change_even_when_still_synthetic(self):
        payload,digest=r.issue_synthetic_receipt(*self.f.args)
        # Change bytes without altering calendar meaning.
        path=self.f.cal/"calendar.json"
        path.write_text(path.read_text()+"\n")
        with self.assertRaisesRegex(ValueError,"artifact snapshot changed"):
            r.verify_synthetic_receipt(payload,digest,*self.f.args)
