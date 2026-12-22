"""Read-only supplemental QDM inventory; optional structural revalidation."""
import argparse
from collections import Counter
import csv
from contextlib import contextmanager
from datetime import date
import fcntl
import json
import os
from pathlib import Path
import re
import stat

from . import qdm_bulk, qdm_context

MAX_MANIFEST = 65536
PUBLISHED = {"published_metadata_only", "structural_only"}


@contextmanager
def existing_acquisition_lock(base, *, exclusive=False):
    """Coordinate with current acquisition without creating a lock or files."""
    folder = qdm_context._directory(base / "data/raw/dukascopy/EURUSD")
    legacy = folder / ".qdm-bulk.lock"
    guard = folder / ".qdm-bulk.lock.flock"
    fd = os.open(guard, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("invalid acquisition lock")
        mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
        if os.path.lexists(legacy):
            raise ValueError("legacy acquisition lock requires inspection")
        if not os.path.samestat(os.fstat(fd), guard.lstat()):
            raise ValueError("acquisition lock changed")
        yield
    finally:
        os.close(fd)


def _artifact(path, directory=False):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not (stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode)):
        raise ValueError("unsafe partition artifact")
    return True


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate manifest field")
        result[key] = value
    return result


def _check_manifest(path, csv_path, symbol, start, stop, verify_content):
    with path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST:
        raise ValueError("oversized manifest")
    m = json.loads(raw, object_pairs_hook=_unique_object)
    if (not isinstance(m, dict) or not qdm_bulk._matches_identity(m, symbol)
            or m.get("start") != str(start) or m.get("end_inclusive") != str(stop)):
        raise ValueError("manifest identity or bounds mismatch")
    v = m.get("validation")
    if (not isinstance(v, dict) or type(v.get("bytes")) is not int
            or v["bytes"] <= 0 or v["bytes"] != csv_path.stat().st_size
            or type(v.get("ticks")) is not int or v["ticks"] <= 0
            or not isinstance(v.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", v["sha256"])
            or v.get("timezone") != "unconfirmed"
            or v.get("calendar_reconciled") is not False):
        raise ValueError("invalid structural metadata")
    if verify_content and qdm_bulk.validate(csv_path, start, stop) != v:
        raise ValueError("CSV validation mismatch")


def inspect_partition(root, symbol, start, stop, *, verify_content=False):
    folder = root / symbol / start.strftime("%Y/%m")
    try:
        try:
            qdm_context._directory(folder)
        except FileNotFoundError:
            return "missing"
        final, manifest, part = (folder / n for n in
                                  ("ticks.csv", "manifest.json", "manifest.json.part"))
        has_final, has_manifest, has_part = map(_artifact, (final, manifest, part))
        stage = _artifact(folder / "staging", directory=True)
        log = _artifact(folder / "qdm.log")
        if has_final and has_manifest:
            _check_manifest(manifest, final, symbol, start, stop, verify_content)
            return "structural_only" if verify_content else "published_metadata_only"
        if has_final and has_part and not has_manifest:
            _check_manifest(part, final, symbol, start, stop, verify_content)
            return "interrupted_publication"
        if has_final or has_manifest:
            return "incomplete_partition"
        if stage or log or has_part or any(folder.glob("interrupted-*")):
            return "interrupted_acquisition"
        return "missing"
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, UnicodeError, csv.Error):
        return "invalid_or_unsafe"


def inventory(project_root, symbols, start, end, *, verify_content=False):
    jobs = qdm_context.plan(symbols, start, end)
    base = qdm_context._directory(project_root)
    root = base / "data/context/raw/dukascopy"
    results = []
    with existing_acquisition_lock(base):
        for symbol, first, last in jobs:
            status = inspect_partition(root, symbol, first, last,
                                       verify_content=verify_content)
            results.append({"symbol": symbol, "month": str(first), "status": status})
    counts = {}
    for symbol in symbols:
        rows = [r for r in results if r["symbol"] == symbol]
        counts[symbol] = {"expected": len(rows),
                          "counts": dict(sorted(Counter(r["status"] for r in rows).items())),
                          "first_not_published": next((r["month"] for r in rows
                                                       if r["status"] not in PUBLISHED), None)}
    return {"mode": "structural_revalidation" if verify_content else "metadata_only",
            "expected": len(jobs), "symbols": counts, "partitions": results,
            "all_requested_published": all(r["status"] in PUBLISHED for r in results),
            "calendar_reconciled": False, "research_accepted": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project-root", type=Path, required=True)
    p.add_argument("--symbols", nargs="+", choices=qdm_context.SYMBOLS, required=True)
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument("--end", type=date.fromisoformat, required=True)
    p.add_argument("--verify-content", action="store_true")
    a = p.parse_args()
    result = inventory(a.project_root, a.symbols, a.start, a.end,
                       verify_content=a.verify_content)
    print(json.dumps(result, indent=2))
    return 0 if result["all_requested_published"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
