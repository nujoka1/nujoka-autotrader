"""Explicit offline recovery of a validated interrupted supplemental publication."""
import argparse
import calendar
from datetime import date, timedelta
import json
import os
from pathlib import Path

from . import qdm_context
from .qdm_context_inventory import (
    _artifact, _check_manifest, existing_acquisition_lock,
)


def _sync(path, *, directory=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    if directory:
        flags |= os.O_DIRECTORY
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def recover(project_root, symbol, month, *, apply=False):
    """Validate exactly one month; never invoke QDM or infer provider cache state."""
    if type(month) is not date or month.day != 1 or type(apply) is not bool:
        raise ValueError("a month-aligned date and explicit apply flag are required")
    stop = date(month.year, month.month, calendar.monthrange(month.year, month.month)[1])
    qdm_context.plan([symbol], month, stop + timedelta(days=1))
    base = qdm_context._directory(project_root)
    root = base / "data/context/raw/dukascopy" / symbol / month.strftime("%Y/%m")
    result = {"symbol": symbol, "month": str(month), "apply": apply,
              "calendar_reconciled": False, "research_accepted": False}
    with existing_acquisition_lock(base, exclusive=apply):
        try:
            folder = qdm_context._directory(root)
        except FileNotFoundError:
            return dict(result, status="no_recoverable_publication")
        final, manifest, part = (folder / n for n in
                                  ("ticks.csv", "manifest.json", "manifest.json.part"))
        has_final, has_manifest, has_part = map(_artifact, (final, manifest, part))
        stage = folder / "staging"
        has_stage = _artifact(stage, directory=True)
        if has_manifest:
            if not has_final or has_part:
                raise ValueError("ambiguous or incomplete final publication")
            _check_manifest(manifest, final, symbol, month, stop, True)
            return dict(result, status="already_structural_only")
        if not has_part:
            if has_final:
                raise ValueError("final CSV lacks validation manifest")
            return dict(result, status="no_recoverable_publication")
        if has_final:
            candidate = final
            source = "final_csv"
        else:
            if not has_stage:
                return dict(result, status="no_recoverable_publication")
            entries = list(stage.iterdir())
            if len(entries) != 1:
                raise ValueError("ambiguous staging contents")
            candidate = entries[0]
            if (not _artifact(candidate) or candidate.suffix != ".csv"
                    or not candidate.name.startswith(symbol + "-")):
                raise ValueError("unexpected staged export identity")
            source = "staged_csv"
        _check_manifest(part, candidate, symbol, month, stop, True)
        if not apply:
            return dict(result, status="recoverable_structural_only", source=source)

        # The current cooperative exclusive lock is retained through validation
        # and both renames. Only previously validated bytes can be published.
        # If interrupted after the first rename, final CSV + part remains a
        # recoverable state. No overwrite of a preexisting final is attempted.
        _sync(candidate)
        _sync(part)
        _sync(folder, directory=True)
        if source == "staged_csv":
            _sync(stage, directory=True)
            if os.path.lexists(final) or os.path.lexists(manifest):
                raise ValueError("publication destination changed")
            candidate.rename(final)
            _sync(stage, directory=True)
            _sync(folder, directory=True)
        if os.path.lexists(manifest):
            raise ValueError("manifest destination changed")
        part.rename(manifest)
        _sync(folder, directory=True)
        return dict(result, status="recovered_structural_only", source=source)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project-root", type=Path, required=True)
    p.add_argument("--symbol", choices=qdm_context.SYMBOLS, required=True)
    p.add_argument("--month", type=date.fromisoformat, required=True)
    p.add_argument("--apply", action="store_true",
                   help="publish only if full validation matches the existing temporary manifest")
    a = p.parse_args()
    result = recover(a.project_root, a.symbol, a.month, apply=a.apply)
    print(json.dumps(result, indent=2))
    return int(result["status"] == "no_recoverable_publication")


if __name__ == "__main__":
    raise SystemExit(main())
