"""Read completed QDM partitions; publish immutable UTC Parquet snapshots."""
import argparse
import csv
import hashlib
import json
import os
import shutil
import tempfile
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from .development_boundary import development_month, guard_paths, check_manifest_month
from .processing_lock import lock as processing_lock
from .qdm_bulk import HEADER, months, validate

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

def integer_price(value):
    p=Decimal(value)*100000
    if not p.is_finite() or p!=p.to_integral_value() or not 0<p<2**63:
        raise ValueError("price not representable in integer points")
    return int(p)

def batches(path,size=65536):
    if not 1<=size<=262144:
        raise ValueError("invalid batch size")
    with path.open(newline="",encoding="utf-8-sig") as f:
        reader=csv.reader(f)
        if next(reader,None)!=HEADER:
            raise ValueError("unexpected header")
        rows=[]
        for stamp,bid,ask,volume in reader:
            t=datetime.strptime(stamp,"%Y%m%d %H:%M:%S.%f").replace(tzinfo=timezone.utc)
            b,a=integer_price(bid),integer_price(ask)
            v=Decimal(volume)
            if not b<=a or not v.is_finite() or v<0 or v!=v.to_integral_value() or v>=2**63:
                raise ValueError("unsupported quote or volume")
            rows.append((t,b,a,int(v)))
            if len(rows)==size:
                yield rows
                rows=[]
        if rows:
            yield rows

def convert(raw,dest,start,stop,utc_confirmed=False):
    development_month(start, stop)
    if utc_confirmed is not True:
        raise ValueError("explicit UTC provenance confirmation required")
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
        if m["source_sha256"]!=expected["sha256"] or sha(source)!=expected["sha256"] or sha(dest/"ticks.parquet")!=m["parquet_sha256"] or pq.ParquetFile(dest/"ticks.parquet").metadata.num_rows!=expected["ticks"]:
            raise ValueError("existing warehouse mismatch")
        return "reused"
    if validate(source,start,stop)!=expected:
        raise ValueError("source manifest mismatch")
    dest.parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(dest.parent).free<100*1024**3:
        raise RuntimeError("disk reserve reached")
    stage=Path(tempfile.mkdtemp(prefix=".warehouse-",dir=dest.parent))
    try:
        schema=pa.schema([("timestamp",pa.timestamp("ms",tz="UTC")),("bid_points",pa.int64()),("ask_points",pa.int64()),("source_volume",pa.int64())])
        output=stage/"ticks.parquet"
        n=0
        with pq.ParquetWriter(output,schema,compression="zstd") as writer:
            for batch in batches(source):
                table=pa.Table.from_arrays([pa.array(col,type=field.type) for col,field in zip(zip(*batch),schema)],schema=schema)
                writer.write_table(table)
                n+=len(batch)
        if n!=expected["ticks"] or sha(source)!=expected["sha256"] or pq.ParquetFile(output).metadata.num_rows!=n:
            raise ValueError("conversion reconciliation failed")
        manifest={"source_sha256":expected["sha256"],"parquet_sha256":sha(output),"rows":n,"start":str(start),"end_inclusive":str(stop),"timezone":"UTC","timezone_evidence":"operator confirmed QDM symbol metadata; not independently queried per month","price_scale":100000,"calendar_reconciled":False,"volume_semantics":"source field, not verified traded volume"}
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
