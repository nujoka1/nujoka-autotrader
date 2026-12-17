"""Incremental observation-only paper benchmark over a bounded JSONL stream.
No broker orders; each report is a historical prefix diagnostic, not a fill ledger.
"""
import argparse
import json
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import sys
from .paper import Quote, benchmark
from .journal import Journal
from .strategies import NAMES

def parse_quote(line):
    if len(line) > 4096:
        raise ValueError("quote line too large")
    obj = json.loads(line)
    if not isinstance(obj, dict) or set(obj) != {"timestamp", "bid", "ask"}:
        raise ValueError("expected timestamp, bid, ask")
    if any(not isinstance(v, str) for v in obj.values()):
        raise ValueError("string fields required")
    stamp = datetime.fromisoformat(obj["timestamp"])
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone required")
    return Quote(stamp.astimezone(timezone.utc), Decimal(obj["bid"]), Decimal(obj["ask"]))

def run(stream, journal, *, max_quotes=1000, window=20):
    if type(max_quotes) is not int or not 1 <= max_quotes <= 10000:
        raise ValueError("invalid quote limit")
    if type(window) is not int or not 2 <= window <= 10000:
        raise ValueError("invalid strategy window")
    if journal.read_after(limit=1):
        raise ValueError("fresh journal required; recovery of positions not implemented")
    quotes = []
    for _ in range(max_quotes):
        line = stream.readline(4097)
        if not line:
            break
        quote = parse_quote(line)
        if quotes and quote.time <= quotes[-1].time:
            raise ValueError("nonincreasing quote time")
        quotes.append(quote)
        report = {name: asdict(benchmark(quotes, name, window=window)) for name in NAMES}
        payload = {"kind":"paper_prefix_diagnostic","quote":{"timestamp":quote.time.isoformat(),"bid":str(quote.bid),"ask":str(quote.ask)},"reports":report}
        payload = json.loads(json.dumps(payload, default=str))
        journal.append(quote.time.isoformat(), payload)
        yield payload

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal",type=Path,required=True)
    parser.add_argument("--max-quotes",type=int,default=1000)
    args=parser.parse_args()
    with Journal(args.journal) as journal:
        for report in run(sys.stdin,journal,max_quotes=args.max_quotes):
            print(json.dumps(report),flush=True)

if __name__ == "__main__":
    main()
