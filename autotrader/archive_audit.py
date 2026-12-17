"""Audit every requested hour without network or mutation."""
import argparse
import json
import lzma
from pathlib import Path
from .history import MAX_COMPRESSED
from .tick_archive import hours, inspect, utc_hour

def audit(root,start,end):
    counts=dict(verified=0,missing=0,orphan=0,invalid=0,ticks=0)
    issues=[]
    for hour in hours(start,end):
        raw=root/"EURUSD"/hour.strftime("%Y/%m/%d/%H.bi5")
        meta=raw.with_suffix(".json")
        if not raw.exists() and not meta.exists():
            status="missing"
        elif not raw.exists() or not meta.exists():
            status="orphan"
        else:
            try:
                with raw.open("rb") as f:
                    actual=inspect(f.read(MAX_COMPRESSED+1),hour)
                record=json.loads(meta.read_text())
                if any(record.get(k)!=v for k,v in actual.items()):
                    raise ValueError("metadata mismatch")
                counts["verified"]+=1
                counts["ticks"]+=actual["ticks"]
                continue
            except (OSError,ValueError,TypeError,AttributeError,EOFError) as exc:
                status="invalid"
            except lzma.LZMAError:
                status="invalid"
        counts[status]+=1
        issues.append({"hour":hour.isoformat(),"status":status})
    return {"counts":counts,"issues":issues,"calendar_reconciled":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path("data/tick_archive"))
    p.add_argument("--start",required=True,type=utc_hour)
    p.add_argument("--end",required=True,type=utc_hour)
    a=p.parse_args()
    result=audit(a.root,a.start,a.end)
    print(json.dumps(result))
    return int(bool(result["issues"]))
if __name__=="__main__":
    raise SystemExit(main())
