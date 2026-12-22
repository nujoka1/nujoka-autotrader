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


def verify_registry(output, symbols, *, allow_empty=False):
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
        if timeframe != "TICK" or row[8] != "Dukascopy":
            raise ValueError("expected Dukascopy tick symbol: " + symbol)
        if timezone == "(UTC) Coordinated Universal Time, DST: No":
            configured = "UTC"
        elif allow_empty and row[3:8] == ["", "", "", "0", "0"]:
            # QDM 126.3239 reports an empty new symbol without timezone
            # metadata until data is acquired. No export is permitted yet.
            configured = None
        else:
            raise ValueError("expected Dukascopy UTC tick symbol: " + symbol)
        found[symbol] = {"symbol": symbol, "instrument": instrument,
                         "timeframe": timeframe, "timezone_configured": configured,
                         "source": row[8]}
    if not header_seen or set(found) != requested:
        raise ValueError("requested symbols are not registered in QDM; register before acquisition")
    return found


def run(qdm, project_root, symbols, start, end, *, reserve_gib=100, journal_progress=False):
    jobs = plan(symbols, start, end)
    if reserve_gib < 100:
        raise ValueError("100 GiB minimum disk reserve")
    base = _directory(project_root)
    # Share the primary current QDM acquisition lock; don't read price data.
    original = _directory(base / "data/raw/dukascopy/EURUSD")
    qdm = Path(qdm).resolve(strict=True)
    with lock(original / ".qdm-bulk.lock") as fd:
        qdm_bulk._ACTIVE_LOCK_FDS.append(fd)
        journal = None
        current = {}
        try:
            if journal_progress:
                from .qdm_progress import ProgressJournal
                journal = ProgressJournal(_directory(base / "data/context/progress", create=True), jobs)
                print(json.dumps({"progress_journal": str(journal.path)}), flush=True)
                journal.record("run_started")
                journal.record("registry_started")
            def inspect(requested, *, allow_empty=False):
                def query():
                    try:
                        return subprocess.run(
                            [str(qdm), "-symbol", "action=list"], cwd=qdm.parent,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=120, check=True, pass_fds=(fd,))
                    except subprocess.CalledProcessError as exc:
                        if not qdm_bulk.license_server_unreachable(exc.returncode, exc.stdout):
                            raise
                        raise qdm_bulk.QdmFailure(
                            "QDM registry license server unreachable",
                            license_unreachable=True) from exc
                registry = qdm_bulk.retry_license_failure(query, "registry")
                return verify_registry(registry.stdout, requested,
                                       allow_empty=allow_empty)

            identities = inspect(symbols, allow_empty=True)
            if journal is not None:
                journal.record("registry_verified")
            root = _directory(base / "data/context/raw/dukascopy", create=True)
            for identity in identities.values():
                print(json.dumps({"registered": identity}), flush=True)
            for symbol, first, last in jobs:
                current = {"symbol": symbol, "month": first}
                if journal is not None:
                    journal.record("partition_started", **current)
                target = _directory(root / symbol, create=True)
                _partition_paths(target, first)
                options = {"symbol": symbol}
                if journal is not None:
                    options["phase_observer"] = lambda phase, context=current: journal.record(phase, **context)
                if identities[symbol]["timezone_configured"] is None:
                    def verify_after_update(symbol=symbol):
                        # Never interpret an unknown timezone as UTC. Require
                        # the populated registry to establish UTC before export.
                        identities[symbol] = inspect([symbol])[symbol]
                        print(json.dumps({"after_update": identities[symbol]}),
                              flush=True)
                    options["verify_after_update"] = verify_after_update
                status = qdm_bulk.acquire(qdm, target, first, last,
                                          reserve_gib, **options)
                print(json.dumps({"symbol": symbol, "month": str(first),
                                  "status": status}), flush=True)
                if journal is not None:
                    journal.record("partition_completed", detail=status, **current)
                current = {}
            if journal is not None:
                journal.record("run_completed")
        except BaseException as exc:
            if journal is not None:
                try:
                    journal.record("run_failed", detail=type(exc).__name__, **current)
                except Exception:
                    exc.add_note("Acquisition progress failure could not be persisted")
            raise
        finally:
            try:
                if journal is not None:
                    journal.close()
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
    parser.add_argument("--journal-progress", action="store_true")
    args = parser.parse_args()
    run(args.qdm, args.project_root, args.symbols, args.start, args.end,
        journal_progress=args.journal_progress)


if __name__ == "__main__":
    main()
