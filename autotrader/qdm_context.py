"""Acquire development-only cross-market Dukascopy tick context via QDM.

Uses qdm_bulk's original monthly publication and structural validation.
No broker connection, strategy or research admission.
"""
import argparse
import csv
import json
import os
import stat
import subprocess
from datetime import date
from pathlib import Path

from . import qdm_bulk
from .processing_lock import lock

SYMBOLS = ("GBPUSD", "USDJPY", "USDCHF", "XAUUSD", "AUDUSD", "USDCAD")
FIRST = date(2016, 12, 1)
CUTOFF = date(2025, 1, 1)
EXPECTED_HEADER = ("Symbol", "Instrument", "Timeframe", "Timezone",
                   "Date from", "Date to", "Total days", "Total records",
                   "Source", "Data type")


def plan(symbols, start, end):
    """Validate the entire request before creating any files or using QDM."""
    if not symbols or len(set(symbols)) != len(symbols) or any(s not in SYMBOLS for s in symbols):
        raise ValueError("choose unique approved supplemental symbols")
    if start < FIRST or end > CUTOFF:
        raise ValueError("supplemental acquisition is restricted to development dates")
    periods = tuple(qdm_bulk.months(start, end))
    return tuple((s, a, b) for s in symbols for a, b in periods)


def _directory(path, create=False):
    """Reject symlinks in every ancestor; do not resolve through them."""
    path = Path(os.path.abspath(path))
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            if not create:
                raise
            current.mkdir()
            mode = current.lstat().st_mode
        if not stat.S_ISDIR(mode):
            raise ValueError("not a real directory: " + str(current))
    return path


def _partition_paths(root, start):
    folder = _directory(root / start.strftime("%Y/%m"), create=True)
    for name in ("ticks.csv", "manifest.json", "manifest.json.part", "qdm.log"):
        path = folder / name
        if os.path.lexists(path) and not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("not a regular partition artifact: " + str(path))
    stage = folder / "staging"
    if os.path.lexists(stage) and not stat.S_ISDIR(stage.lstat().st_mode):
        raise ValueError("not a real staging directory")


def verify_registry(output, symbols):
    """Check only requested symbol metadata; ignore unrelated registry rows."""
    requested = set(symbols)
    found = {}
    header_seen = False
    for line in output.splitlines():
        if line == ",".join(EXPECTED_HEADER):
            header_seen = True
            continue
        if not header_seen or line.split(",", 1)[0] not in requested:
            continue
        row = next(csv.reader([line]))
        if len(row) != len(EXPECTED_HEADER):
            raise ValueError("unexpected QDM symbol registry schema")
        symbol, instrument, timeframe, timezone = row[:4]
        if symbol in found or instrument not in (symbol, symbol + "_dukascopy"):
            raise ValueError("ambiguous QDM instrument for " + symbol)
        if timeframe != "TICK" or timezone != "(UTC) Coordinated Universal Time, DST: No" or row[8] != "Dukascopy":
            raise ValueError("expected Dukascopy UTC tick symbol: " + symbol)
        found[symbol] = {"symbol": symbol, "instrument": instrument,
                         "timeframe": timeframe, "timezone_configured": "UTC",
                         "source": row[8]}
    if not header_seen or set(found) != requested:
        raise ValueError("requested symbols are not registered in QDM; register before acquisition")
    return found


def run(qdm, project_root, symbols, start, end, *, reserve_gib=100):
    jobs = plan(symbols, start, end)
    if reserve_gib < 100:
        raise ValueError("100 GiB minimum disk reserve")
    base = _directory(project_root)
    # Share the primary current QDM acquisition lock; don't read price data.
    original = _directory(base / "data/raw/dukascopy/EURUSD")
    qdm = Path(qdm).resolve(strict=True)
    with lock(original / ".qdm-bulk.lock") as fd:
        qdm_bulk._ACTIVE_LOCK_FDS.append(fd)
        try:
            registry = subprocess.run(
                [str(qdm), "-symbol", "action=list"], cwd=qdm.parent,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, timeout=120, check=True, pass_fds=(fd,))
            identities = verify_registry(registry.stdout, symbols)
            root = _directory(base / "data/context/raw/dukascopy", create=True)
            for identity in identities.values():
                print(json.dumps({"registered": identity}), flush=True)
            for symbol, first, last in jobs:
                target = _directory(root / symbol, create=True)
                _partition_paths(target, first)
                status = qdm_bulk.acquire(qdm, target, first, last,
                                          reserve_gib, symbol=symbol)
                print(json.dumps({"symbol": symbol, "month": str(first),
                                  "status": status}), flush=True)
        finally:
            qdm_bulk._ACTIVE_LOCK_FDS.remove(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qdm", type=Path,
                        default=Path.home() / "Applications/AutoTrader-QDM/qdmcli")
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--symbols", nargs="+", choices=SYMBOLS, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    run(args.qdm, args.project_root, args.symbols, args.start, args.end)


if __name__ == "__main__":
    main()
