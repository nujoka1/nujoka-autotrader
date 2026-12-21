"""Read-only exact monthly CSV -> Parquet -> bid/ask/mid candle audit.

No qualification of real-source origin, market calendar or research permission.
An opt-in full scan, not part of ordinary reuse or acquisition.
"""
import csv
from contextlib import ExitStack
from datetime import timedelta
from itertools import zip_longest
from pathlib import Path

from . import candle_store as candles, warehouse
from .data_qualification import _metadata, _structural_metadata, _keys
from .development_boundary import development_month, guard_paths, path_month
from .experiment_registry import canonical


def compare_candle_rows(rows, readers):
    """Compare all 21 (period, side) streams against direct tick aggregation."""
    expected_keys={(n,s) for n in candles.PERIODS for s in candles.SIDES}
    if type(readers) is not dict or set(readers)!=expected_keys:
        raise ValueError("all period/side candle streams required")
    for key,reader in readers.items():
        if next(reader,None)!=candles.CANDLE_HEADER:
            raise ValueError("unexpected candle header: "+str(key))
    counts={key:0 for key in readers}
    def emit(key,row):
        expected=[(candles.EPOCH+timedelta(minutes=row[0])).isoformat(),
                  *[str(value) for value in row[1:]]]
        if next(readers[key],None)!=expected:
            raise ValueError("candle row parity mismatch: "+str(key))
        counts[key]+=1
    n,observed=candles.derive(rows,emit)
    if not n or any(next(reader,None) is not None for reader in readers.values()):
        raise ValueError("empty or extra candle rows")
    return n,observed,{f"{period}_{side}.csv":count for (period,side),count in counts.items()}


def _roots(raw,parquet,derived,first):
    result=[]
    for path,names in ((raw,("manifest.json","ticks.csv")),
                       (parquet,("manifest.json","ticks.parquet")),
                       (derived,("manifest.json",*(f"{n}_{s}.csv" for n in candles.PERIODS for s in candles.SIDES)))):
        if not isinstance(path,Path) or path_month(path.absolute())!=first:
            raise ValueError("explicit YYYY/MM parity root required")
        guard_paths(path,first,names)
        result.append(path.absolute())
    if any(a==b or a in b.parents or b in a.parents for i,a in enumerate(result) for b in result[i+1:]):
        raise ValueError("parity roots must be separate")
    return result


def audit_month(raw,parquet,derived,first,last):
    development_month(first,last)
    raw,parquet,derived=_roots(raw,parquet,derived,first)
    rm,rmsha=_metadata(raw/"manifest.json")
    wm,wmsha=_metadata(parquet/"manifest.json")
    cm,cmsha=_metadata(derived/"manifest.json")
    _keys(rm,("start","end_inclusive","validation"))
    if rm["start"]!=str(first) or rm["end_inclusive"]!=str(last):
        raise ValueError("raw parity manifest interval mismatch")
    expected=rm["validation"]
    _structural_metadata(expected,first,last)
    warehouse.validate_warehouse_manifest(wm,first,last)
    candles.validate_candle_manifest(cm,wm,first,last)
    if wm["source_sha256"]!=expected["sha256"] or wm["rows"]!=expected["ticks"]:
        raise ValueError("raw/warehouse provenance mismatch")
    artifacts={"raw_manifest":raw/"manifest.json","raw_csv":raw/"ticks.csv",
               "warehouse_manifest":parquet/"manifest.json","parquet":parquet/"ticks.parquet",
               "candle_manifest":derived/"manifest.json",
               **{name:derived/name for name in cm["outputs"]}}
    fingerprints={key:warehouse.sha(path) for key,path in artifacts.items()}
    if (fingerprints["raw_manifest"]!=rmsha or fingerprints["warehouse_manifest"]!=wmsha
            or fingerprints["candle_manifest"]!=cmsha or fingerprints["raw_csv"]!=expected["sha256"]
            or fingerprints["parquet"]!=wm["parquet_sha256"]
            or any(fingerprints[name]!=digest for name,digest in cm["outputs"].items())):
        raise ValueError("parity artifact fingerprint mismatch")
    import pyarrow.parquet as pq
    pf=pq.ParquetFile(artifacts["parquet"])
    source=(row for batch in warehouse.batches(artifacts["raw_csv"]) for row in batch)
    persisted=warehouse.iter_parquet_rows(pf,first,last,wm["rows"])
    sentinel=object()
    count=equal=max_gap=0
    first_stamp=previous=None
    dates=set()
    def rows():
        nonlocal count,equal,max_gap,first_stamp,previous
        for a,b in zip_longest(source,persisted,fillvalue=sentinel):
            if a is sentinel or b is sentinel or a!=b:
                raise ValueError("raw/Parquet row parity mismatch at row "+str(count+1))
            t,bid,ask,volume=b
            if first_stamp is None:
                first_stamp=t
            if previous is not None:
                equal+=int(t==previous)
                max_gap=max(max_gap,(t-previous)//timedelta(milliseconds=1))
            previous=t
            dates.add(t.date().isoformat())
            count+=1
            yield t,bid,ask
    with ExitStack() as stack:
        readers={(n,s):csv.reader(stack.enter_context((derived/f"{n}_{s}.csv").open(
                     "r",encoding="utf-8",newline="")),strict=True)
                 for n in candles.PERIODS for s in candles.SIDES}
        n,observed,counts=compare_candle_rows(rows(),readers)
    structural={"sha256":fingerprints["raw_csv"],"bytes":artifacts["raw_csv"].stat().st_size,
                "ticks":count,"first":first_stamp.replace(tzinfo=None).isoformat(),
                "last":previous.replace(tzinfo=None).isoformat(),"same_timestamp_rows":equal,
                "max_gap_ms":max_gap,"observed_dates":sorted(dates),"timezone":"unconfirmed",
                "calendar_reconciled":False}
    coverage=candles.coverage(observed,first,last)
    if (n!=count or count!=wm["rows"] or canonical(structural)!=canonical(expected)
            or any(canonical(cm.get(k))!=canonical(v) for k,v in coverage.items())):
        raise ValueError("parity structural count or coverage mismatch")
    _roots(raw,parquet,derived,first)
    if fingerprints!={key:warehouse.sha(path) for key,path in artifacts.items()}:
        raise ValueError("parity artifacts changed during audit")
    return {"protocol":"warehouse_candle_parity_v1","start":str(first),"end_inclusive":str(last),
            "ticks":count,"candle_rows":counts,"fingerprints":fingerprints,
            "raw_parquet_row_parity":True,"candle_row_parity":True,
            "source_clock_independently_verified":False,"calendar_reconciled":False,
            "research_accepted":False,"trading_authorized":False}
