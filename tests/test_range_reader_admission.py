"""Whole-range admission tests; all files and prices are synthetic."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from autotrader import capital_replay, ml_baseline, research_replay, walk_forward
from autotrader.development_boundary import guard_new_report, guard_paths
from autotrader.warehouse import sha


class RangeReaderAdmissionTests(unittest.TestCase):
    first = date(2016,12,1)
    end = date(2017,2,1)
    keys = ["2016/12", "2017/01"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w, self.c = self.root/"warehouse", self.root/"candles"

    def month(self, first, last):
        folder = self.c/first.strftime("%Y/%m")
        folder.mkdir(parents=True)
        start = datetime.combine(first, datetime.min.time(), timezone.utc)
        data = folder/"15_mid.csv"
        rows = [(start+timedelta(minutes=15*i)).isoformat()+f",{1000+i*20},{1000+i*20},{1000+i*20},{1000+i*20},1\n"
                for i in range(25)]
        data.write_text("timestamp_utc,open_x2,high_x2,low_x2,close_x2,tick_count\n"+"".join(rows))
        digest = sha(data)
        (folder/"manifest.json").write_text(json.dumps({"start":str(first),
            "end_inclusive":str(last),"price_scale":200000,"outputs":{"15_mid.csv":digest}}))
        return folder, digest

    def two(self):
        return (self.month(self.first,date(2016,12,31)),
                self.month(date(2017,1,1),date(2017,1,31)))

    def test_relative_partition_cannot_hide_dated_cwd(self):
        saved = Path.cwd()
        dated = self.root/"2025/01"
        dated.mkdir(parents=True)
        try:
            os.chdir(dated)
            with patch.object(Path, "read_text", side_effect=AssertionError("content read")), self.assertRaises(ValueError):
                guard_paths(Path("nested"), self.first, ("manifest.json",))
        finally:
            os.chdir(saved)

    def test_walk_forward_denies_later_alias_before_any_runner(self):
        (self.c/"2017").mkdir(parents=True)
        (self.c/"2017/01").symlink_to(self.root/"missing", target_is_directory=True)
        def runner(*args, **kwargs):
            raise AssertionError("runner called before full admission")
        with self.assertRaisesRegex(ValueError, "alias"):
            walk_forward.evaluate(self.w,self.c,self.keys,train=1,test=1,runner=runner)

    def test_walk_forward_builtin_reader_requires_all_artifacts_before_replay(self):
        for root, names in ((self.w, ("manifest.json","ticks.parquet")),
                            (self.c, ("manifest.json","15_mid.csv"))):
            folder = root/"2016/12"
            folder.mkdir(parents=True)
            for name in names:
                (folder/name).write_text("fixture")
        with patch.object(research_replay, "run_many", side_effect=AssertionError("replay called")), self.assertRaisesRegex(ValueError,"missing completed"):
            walk_forward.evaluate(self.w,self.c,self.keys,train=1,test=1)

    def test_walk_forward_rejects_reserved_range_before_stat(self):
        with patch.object(Path, "lstat", side_effect=AssertionError("filesystem accessed")), self.assertRaises(ValueError):
            walk_forward.keys(self.first,date(2025,2,1))

    def test_ml_later_alias_rejected_before_manifest_reads(self):
        self.month(self.first,date(2016,12,31))
        (self.c/"2017").mkdir()
        (self.c/"2017/01").symlink_to(self.root/"missing",target_is_directory=True)
        with patch.object(Path,"read_text",side_effect=AssertionError("manifest read")), self.assertRaisesRegex(ValueError,"alias"):
            ml_baseline.load(self.c,self.first,self.end,20)

    def test_ml_later_manifest_wrong_month_rejected_before_price_hash(self):
        _,(folder,_) = self.two()
        path=folder/"manifest.json"
        m=json.loads(path.read_text())
        m.update(start="2025-01-01",end_inclusive="2025-01-31")
        path.write_text(json.dumps(m))
        with patch.object(ml_baseline,"sha",side_effect=AssertionError("price hashed")), self.assertRaisesRegex(ValueError,"manifest does not match"):
            ml_baseline.load(self.c,self.first,self.end,20)

    def test_ml_later_missing_payload_rejected_before_manifest_read(self):
        _,(folder,_) = self.two()
        (folder/"15_mid.csv").unlink()
        with patch.object(Path,"read_text",side_effect=AssertionError("manifest read")), self.assertRaisesRegex(ValueError,"missing completed"):
            ml_baseline.load(self.c,self.first,self.end,20)

    def test_ml_later_invalid_digest_rejected_before_price_access(self):
        _,(folder,_) = self.two()
        path=folder/"manifest.json"
        m=json.loads(path.read_text())
        m["outputs"]["15_mid.csv"]="invalid"
        path.write_text(json.dumps(m))
        with patch.object(ml_baseline,"sha",side_effect=AssertionError("price hashed")), self.assertRaisesRegex(ValueError,"provenance"):
            ml_baseline.load(self.c,self.first,self.end,20)

    def test_ml_valid_synthetic_range(self):
        (_,first_sha),(_,second_sha)=self.two()
        rows, hashes=ml_baseline.load(self.c,self.first,self.end,20)
        self.assertEqual(len(rows),2)
        self.assertEqual(hashes,dict(zip(self.keys,(first_sha,second_sha))))
        self.assertLess(rows[0].label_end_ms,rows[1].available_ms)

    def test_report_destinations_reject_alias_existing_and_date_mismatch(self):
        target=self.root/"existing.json"
        target.write_text("{}")
        alias=self.root/"alias.json"
        alias.symlink_to(self.root/"missing")
        with self.assertRaisesRegex(ValueError,"alias"):
            guard_new_report(alias)
        with self.assertRaises(FileExistsError):
            guard_new_report(target)
        for filename in ("2025-01.json","2025-01-regime.json","2017-01.json"):
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                guard_new_report(self.root/filename, first=self.first)
        path=self.root/"2016-12-regime.json"
        self.assertEqual(guard_new_report(path,first=self.first),path)
        self.assertFalse(path.exists())

    def test_research_clis_reject_output_alias_before_runner(self):
        output=self.root/"redirected.json"
        output.symlink_to(self.root/"missing")
        cases=(
            (walk_forward,"evaluate",["--end","2020-01-01"]),
            (ml_baseline,"load",["--start","2016-12-01","--cutoff","2017-01-01","--end","2017-02-01"]),
            (research_replay,"run",["--month","2016-12"]),
            (capital_replay,"run_month",["--month","2016-12"]),
        )
        for module,runner,args in cases:
            with self.subTest(module=module.__name__), patch("sys.argv",[module.__name__,*args,"--output",str(output)]), patch.object(
                    module,runner,side_effect=AssertionError("research run before output admission")), self.assertRaises(SystemExit) as caught:
                module.main()
            self.assertEqual(caught.exception.code,2)

    def test_ml_report_manifest_change_detected_before_price_access(self):
        (folder,_),_=self.two()
        real_read=Path.read_text
        changed=False
        target=folder/"manifest.json"
        def reader(path,*args,**kwargs):
            nonlocal changed
            value=real_read(path,*args,**kwargs)
            if path==target:
                if changed:
                    return value+" "
                changed=True
            return value
        with patch.object(Path,"read_text",reader), patch.object(ml_baseline,"sha",side_effect=AssertionError("price hashed")), self.assertRaisesRegex(ValueError,"provenance"):
            ml_baseline.load(self.c,self.first,self.end,20)
