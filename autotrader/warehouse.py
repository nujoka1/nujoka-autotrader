"""Read completed QDM partitions; publish immutable UTC Parquet snapshots."""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from .development_boundary import development_month, guard_paths, check_manifest_month, require_named_partitions
from .processing_lock import lock as processing_lock
from .qdm_bulk import HEADER, months, validate
from .price_units import (POINT_SCALE, parse_point_price, parse_source_volume,
                          quote_points, source_volume)

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

QDM_STAMP = re.compile(r"[0-9]{8} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{1,6}")


def integer_price(value):
    return parse_point_price(value)


def parse_qdm_timestamp(value):
    if type(value) is not str or QDM_STAMP.fullmatch(value) is None:
        raise ValueError("invalid QDM millisecond timestamp")
    stamp = datetime.strptime(value,"%Y%m%d %H:%M:%S.%f").replace(tzinfo=timezone.utc)
    if stamp.microsecond%1000:
        raise ValueError("QDM sub-millisecond timestamp")
    return stamp


def batches(path,size=65536):
    if type(size) is not int or not 1<=size<=262144:
        raise ValueError("invalid batch size")
    with path.open(newline="",encoding="utf-8-sig") as f:
        reader=csv.reader(f, strict=True)
        if next(reader,None)!=HEADER:
            raise ValueError("unexpected header")
        rows=[]
        previous=None
        for stamp,bid,ask,volume in reader:
            t=parse_qdm_timestamp(stamp)
            if previous is not None and t<previous:
                raise ValueError("reversed ticks")
            previous=t
            b,a=quote_points(integer_price(bid),integer_price(ask))
            v=parse_source_volume(volume)
            rows.append((t,b,a,v))
            if len(rows)==size:
                yield rows
                rows=[]
        if rows:
            yield rows


def _fingerprint(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}",value) is None:
        raise ValueError("invalid warehouse fingerprint")
    return value


def validate_warehouse_manifest(m,start,stop):
    development_month(start,stop)
    check_manifest_month(m,start)
    if (m.get("timezone")!="UTC" or type(m.get("price_scale")) is not int
            or m["price_scale"]!=POINT_SCALE or type(m.get("rows")) is not int
            or m["rows"]<=0 or m.get("calendar_reconciled") is not False):
        raise ValueError("invalid warehouse scale/timezone/count/qualification flags")
    _fingerprint(m.get("source_sha256"))
    _fingerprint(m.get("parquet_sha256"))
    return m


def parquet_schema():
    import pyarrow as pa
    return pa.schema([("timestamp",pa.timestamp("ms",tz="UTC")),("bid_points",pa.int64()),
                      ("ask_points",pa.int64()),("source_volume",pa.int64())])


def check_parquet(pf,rows):
    if (not pf.schema_arrow.equals(parquet_schema(),check_metadata=False)
            or type(rows) is not int or rows<=0 or pf.metadata.num_rows!=rows):
        raise ValueError("warehouse Parquet schema or row count mismatch")


def iter_parquet_rows(pf,start,stop,expected_rows):
    """Exact declared monthly UTC/int64 rows; rejects nulls and truncation."""
    development_month(start,stop)
    check_parquet(pf,expected_rows)
    lo=datetime.combine(start,datetime.min.time(),timezone.utc)
    hi=datetime.combine(stop+timedelta(days=1),datetime.min.time(),timezone.utc)
    previous=None
    n=0
    for batch in pf.iter_batches(batch_size=65536,columns=["timestamp","bid_points","ask_points","source_volume"]):
        for t,b,a,v in zip(*(batch.column(i).to_pylist() for i in range(4))):
            if (not isinstance(t,datetime) or t.utcoffset()!=timedelta(0) or t.microsecond%1000
                    or not lo<=t<hi or previous is not None and t<previous):
                raise ValueError("warehouse UTC timestamp outside interval or reversed")
            b,a=quote_points(b,a)
            v=source_volume(v)
            previous=t
            n+=1
            yield t,b,a,v
    if n!=expected_rows:
        raise ValueError("warehouse streamed row count mismatch")


def convert(raw,dest,start,stop,utc_confirmed=False):
    development_month(start, stop)
    if utc_confirmed is not True:
        raise ValueError("explicit UTC provenance confirmation required")
    require_named_partitions(start, raw, dest)
    guard_paths(raw, start, ("manifest.json", "ticks.csv"))
    guard_paths(dest, start, ("manifest.json", "ticks.parquet"))
    import pyarrow as pa
    import pyarrow.parquet as pq
    source=raw/"ticks.csv"
    meta=raw/"manifest.json"
    recorded=json.loads(meta.read_text())
    if recorded["start"]!=str(start) or recorded["end_inclusive"]!=str(stop):
        raise ValueError("manifest interval mismatch")
    expected=recorded["validation"]
    if dest.exists():
        m=json.loads((dest/"manifest.json").read_text())
        check_manifest_month(m, start)
        validate_warehouse_manifest(m,start,stop)
        if (m["rows"]!=expected["ticks"] or m["source_sha256"]!=expected["sha256"]
                or sha(source)!=expected["sha256"] or sha(dest/"ticks.parquet")!=m["parquet_sha256"]):
            raise ValueError("existing warehouse mismatch")
        check_parquet(pq.ParquetFile(dest/"ticks.parquet"),m["rows"])
        return "reused"
    if validate(source,start,stop)!=expected:
        raise ValueError("source manifest mismatch")
    dest.parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(dest.parent).free<100*1024**3:
        raise RuntimeError("disk reserve reached")
    stage=Path(tempfile.mkdtemp(prefix=".warehouse-",dir=dest.parent))
    try:
        schema=parquet_schema()
        output=stage/"ticks.parquet"
        n=0
        with pq.ParquetWriter(output,schema,compression="zstd") as writer:
            for batch in batches(source):
                table=pa.Table.from_arrays([pa.array(col,type=field.type) for col,field in zip(zip(*batch),schema)],schema=schema)
                writer.write_table(table)
                n+=len(batch)
        if n!=expected["ticks"] or sha(source)!=expected["sha256"]:
            raise ValueError("conversion reconciliation failed")
        check_parquet(pq.ParquetFile(output),n)
        manifest={"source_sha256":expected["sha256"],"parquet_sha256":sha(output),"rows":n,"start":str(start),"end_inclusive":str(stop),"timezone":"UTC","timezone_evidence":"operator confirmed QDM symbol metadata; not independently queried per month","price_scale":POINT_SCALE,"calendar_reconciled":False,"volume_semantics":"source field, not verified traded volume"}
        (stage/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
        os.rename(stage,dest)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return "converted"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw",type=Path,default=Path("data/raw/dukascopy/EURUSD"))
    p.add_argument("--dest",type=Path,default=Path("data/parquet/EURUSD"))
    p.add_argument("--start",type=date.fromisoformat,default=date(2016,12,1))
    p.add_argument("--end",type=date.fromisoformat,default=date(2025,1,1))
    p.add_argument("--confirm-utc",action="store_true")
    a=p.parse_args()
    if not a.confirm_utc:
        p.error("confirm UTC source metadata before conversion")
    if not date(2016,12,1)<=a.start<a.end<=date(2025,1,1):
        p.error("outside development period")
    list(months(a.start,a.end))
    a.dest.mkdir(parents=True,exist_ok=True)
    lock=a.dest/".warehouse.lock"
    with processing_lock(lock):
        for start,stop in months(a.start,a.end):
            key=start.strftime("%Y/%m")
            source=a.raw/key
            if not (source/"manifest.json").is_file():
                print(key,"not_ready",flush=True)
                continue
            print(key,convert(source,a.dest/key,start,stop,True),flush=True)
if __name__=="__main__":
    main()
