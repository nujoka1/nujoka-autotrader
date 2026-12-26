"""Application-level date admission for historical research.

This is not an OS access-control boundary. A mislabelled or copied partition
must still be excluded by independent storage permissions and provenance.
"""
import calendar
import os
import re
import stat
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

START = date(2016, 12, 1)
END = date(2025, 1, 1)  # exclusive


def development_range(start, end):
    """Check the complete half-open month range before filesystem access."""
    if (type(start) is not date or type(end) is not date
            or start.day != 1 or end.day != 1
            or not START <= start < end <= END):
        raise ValueError("outside development period or invalid month range")
    return start, end


def development_month(first, last=None):
    """Validate an individual full calendar month, with inclusive last day."""
    if type(first) is not date or first.day != 1 or not START <= first < END:
        raise ValueError("outside development period or invalid month")
    expected_last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    if last is not None and (type(last) is not date or last != expected_last):
        raise ValueError("inconsistent development month end")
    return first, expected_last


def parse_month(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise ValueError("invalid development month")
    return development_month(date.fromisoformat(value + "-01"))[0]


def path_month(path):
    """Inspect a partition's lexical YYYY/MM suffix without opening it."""
    if not isinstance(path, Path) or ".." in path.parts:
        raise ValueError("invalid partition path")
    # Include lexical current-directory ancestors; relative paths must not
    # hide a dated parent. absolute() does not resolve symbolic links.
    path = path.absolute()
    # Refuse nested date-labelled paths as well; a partition is a leaf.
    for i in range(len(path.parts) - 2):
        year, month = path.parts[i:i+2]
        if re.fullmatch(r"[0-9]{4}", year) and re.fullmatch(r"[0-9]{1,2}", month):
            raise ValueError("nested or ambiguous partition path")
    if len(path.parts) >= 2 and re.fullmatch(r"[0-9]{4}", path.parent.name):
        return parse_month(path.parent.name + "-" + path.name)
    return None


def _not_alias(path, *, directory=False):
    # Walk lexical components with lstat, without following symlinks or
    # opening payloads. Missing artifacts are allowed for first publication.
    absolute = Path(os.path.abspath(path))
    for component in (*reversed(absolute.parents), absolute):
        try:
            info = component.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISLNK(info.st_mode):
            raise ValueError("partition alias or symlink is not permitted")
        if component != absolute or directory:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("partition ancestor must be a directory")
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("partition artifact must be a regular single-link file")


def require_named_partitions(first, *paths):
    """Require every partition's lexical YYYY/MM binding before metadata access.

    This is a date admission check, not independent custody or OS isolation.
    Missing but correctly named output partitions are permitted.
    """
    development_month(first)
    for path in paths:
        named = path_month(path)
        if named is None:
            raise ValueError("explicit development YYYY/MM partition required")
        if named != first:
            raise ValueError("partition path does not match development month")


def guard_paths(path, first, filenames):
    """Validate date binding and prohibit aliases and nonregular artifacts before opening files."""
    development_month(first)
    named = path_month(path)
    if named is not None and named != first:
        raise ValueError("partition path does not match development month")
    _check_aliases(path, filenames)


def _check_aliases(path, filenames):
    _not_alias(path, directory=True)
    for name in filenames:
        if not isinstance(name, str) or Path(name).name != name or name in ("", ".", ".."):
            raise ValueError("artifact must be a simple filename")
        _not_alias(path / name)


def guard_root(path, filenames=()):
    """Admit a non-partition storage root without resolving away aliases."""
    if not isinstance(path, Path) or ".." in path.parts:
        raise ValueError("invalid storage root")
    absolute = Path(os.path.abspath(path))
    if path_month(absolute) is not None or any(
            re.fullmatch(r"[0-9]{4}-[0-9]{2}", part) for part in absolute.parts):
        raise ValueError("storage root cannot be a dated partition")
    _check_aliases(absolute, filenames)
    return absolute


def guard_utc_interval(start, end):
    """Admit a UTC half-open development interval, including sub-month pilots."""
    if (type(start) is not datetime or type(end) is not datetime
            or start.utcoffset() != timedelta(0) or end.utcoffset() != timedelta(0)
            or not datetime.combine(START, datetime.min.time(), timezone.utc)
            <= start < end <= datetime.combine(END, datetime.min.time(), timezone.utc)):
        raise ValueError("outside development period or invalid UTC interval")
    return start, end


def guard_month_file(path, first):
    """Require a real YYYY/MM-labelled input; check the label before content access."""
    development_month(first)
    if not isinstance(path, Path) or path_month(path.parent.absolute()) != first:
        raise ValueError("input must be in its explicit development YYYY/MM partition")
    guard_paths(path.parent, first, (path.name,))
    return path


def guard_new_report(path, *, first=None):
    """Admit an exclusive development report destination before research starts."""
    if not isinstance(path, Path):
        raise ValueError("invalid report path")
    if first is not None:
        development_month(first)
    label = re.match(r"^([0-9]{4}-[0-9]{2})(?:[._-]|$)", path.name)
    if label:
        named = parse_month(label.group(1))
        if first is not None and named != first:
            raise ValueError("report path does not match development month")
    result = guard_root(path.parent, (path.name,)) / path.name
    if result.exists():
        raise FileExistsError("report already exists")
    return result


def guard_report(root, first):
    """Bind a monthly report filename to an admitted development month."""
    development_month(first)
    name = first.strftime("%Y-%m") + ".json"
    return guard_root(root, (name,)) / name


def guard_legacy_unnamed(path, filenames):
    """Transitional old single-fixture API; does not establish date provenance."""
    if path_month(path) is not None:
        raise ValueError("legacy unnamed partition required")
    _check_aliases(path, filenames)


def infer_month(warehouse, candles, first=None):
    """For direct multi-candidate replay, require a month or matching YYYY/MM."""
    w, c = path_month(warehouse), path_month(candles)
    if first is None:
        if w is None or c is None or w != c:
            raise ValueError("explicit development month or matching partition paths required")
        first = w
    development_month(first)
    if any(m is not None and m != first for m in (w, c)):
        raise ValueError("partition path does not match development month")
    return first


def check_manifest_month(manifest, first):
    first, last = development_month(first)
    if (not isinstance(manifest, dict) or manifest.get("start") != first.isoformat()
            or manifest.get("end_inclusive") != last.isoformat()):
        raise ValueError("manifest does not match development month")
