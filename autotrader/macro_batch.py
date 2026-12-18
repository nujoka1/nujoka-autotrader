"""Resumable qualification-only FRED batch, in an isolated private directory."""
import argparse
from contextlib import contextmanager
from datetime import date
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

from .macro_acquisition import AcquisitionError, canonical, publish, unique_object, reject_constant
from .macro_bulk import collect, PAGE, MAX_ROWS
from .macro_catalogue import CATALOGUE, START, END, qualify

PILOT = ("FEDFUNDS", "ECBDFR", "CPIAUCSL")
MAX_ARTIFACT_BYTES = 32 * 1024 * 1024


def scope(mode):
    if mode == "pilot":
        return "pilot-2017-q1", PILOT, date(2017, 1, 1), date(2017, 3, 31)
    if mode == "full":
        return "development-2015-2024", tuple(CATALOGUE), START, END
    raise AcquisitionError("unknown batch scope")


def verify(bundle, series, start, end):
    """Revalidate completed artifacts before reuse, including all date bounds."""
    if type(bundle) is not dict or set(bundle) != {"manifest", "observations"}:
        raise AcquisitionError("invalid bundle")
    m, rows = bundle["manifest"], bundle["observations"]
    query = dict(series_id=series, observation_start=start.isoformat(),
                 observation_end=end.isoformat(), realtime_start=start.isoformat(),
                 realtime_end=end.isoformat(), output_type=1, units="lin",
                 sort_order="asc", order_by="observation_date", limit=PAGE,
                 file_type="json")
    expected = dict(schema_version=1, source="FRED/ALFRED", series_id=series,
                    query=query, timestamp_precision="date_only",
                    publication_timestamp=None, availability_timestamp=None,
                    intraday_eligible=False, licensing_status="pending",
                    vintage_completeness_verified=False, research_accepted=False)
    if type(m) is not dict or any(k not in m or type(m[k]) is not type(v) or m[k] != v
                                  for k, v in expected.items()):
        raise AcquisitionError("artifact manifest mismatch")
    if type(rows) is not list or not 1 <= len(rows) <= MAX_ROWS:
        raise AcquisitionError("invalid artifact row count")
    previous = None
    missing = 0
    for row in rows:
        try:
            qualify(series, row, start, end)
        except (ValueError, TypeError):
            raise AcquisitionError("invalid artifact observation") from None
        if previous is not None and (
            row["date"] < previous["date"]
            or (row["date"] == previous["date"]
                and row["realtime_start"] <= previous["realtime_end"])
        ):
            raise AcquisitionError("artifact order or vintage overlap")
        previous = row
        missing += row["value"] == "."
    if missing == len(rows):
        raise AcquisitionError("all artifact values missing")
    counts = {"rows": len(rows), "provider_reported_count": len(rows),
              "missing_values": missing}
    if any(type(m.get(k)) is not int or m[k] != v for k, v in counts.items()):
        raise AcquisitionError("artifact count mismatch")
    digest = hashlib.sha256(canonical(rows)).hexdigest()
    if m.get("observations_sha256") != digest:
        raise AcquisitionError("artifact checksum mismatch")
    return {"series_id": series, "rows": len(rows), "missing_values": missing,
            "observations_sha256": digest}


def private_directory(path):
    """Only local non-alias directories; output root must be private."""
    if not path.is_absolute() or len(path.parts) < 2 or ".." in path.parts:
        raise AcquisitionError("absolute non-alias output path required")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if current == path:
            try:
                current.mkdir(mode=0o700)
            except FileExistsError:
                pass
        st = current.lstat()
        if not stat.S_ISDIR(st.st_mode):
            raise AcquisitionError("output path contains non-directory or symlink")
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise AcquisitionError("output directory must be owner-private")
    return path


@contextmanager
def batch_lock(root):
    fd = os.open(root / ".batch.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                or st.st_uid != os.getuid() or st.st_mode & 0o077):
            raise AcquisitionError("invalid batch lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def read_bundle(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                or st.st_uid != os.getuid() or st.st_mode & 0o077
                or st.st_size > MAX_ARTIFACT_BYTES):
            raise AcquisitionError("invalid artifact file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(MAX_ARTIFACT_BYTES + 1)
        if len(data) > MAX_ARTIFACT_BYTES:
            raise AcquisitionError("artifact size limit exceeded")
        return json.loads(data, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise AcquisitionError("invalid artifact JSON") from None
    finally:
        os.close(fd)


def run(root, key, mode="pilot", *, acquire=collect, sleeper=time.sleep, emit=print):
    """Resume at series boundaries, never blindly resume provider offsets."""
    name, series_ids, start, end = scope(mode)
    if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9]{32}", key):
        raise AcquisitionError("missing or invalid FRED_API_KEY")
    root = private_directory(root)
    with batch_lock(root):
        if mode == "full":
            pilot_name, pilot_ids, pilot_start, pilot_end = scope("pilot")
            pilot_folder = root / pilot_name
            if not pilot_folder.is_dir() or pilot_folder.is_symlink():
                raise AcquisitionError("successful pilot required before full acquisition")
            private_directory(pilot_folder)
            for sid in pilot_ids:
                verify(read_bundle(pilot_folder / (sid + ".json")), sid, pilot_start, pilot_end)
        folder = private_directory(root / name)
        completed = {}
        for series in series_ids:
            path = folder / (series + ".json")
            if os.path.lexists(path):
                completed[series] = verify(read_bundle(path), series, start, end)
        summary_path = folder / "acquisition_manifest.json"
        if os.path.lexists(summary_path):
            expected = {"scope": name, "series": [completed[s] for s in series_ids if s in completed],
                        "completed": len(completed), "research_accepted": False}
            if len(completed) != len(series_ids) or read_bundle(summary_path) != expected:
                raise AcquisitionError("existing acquisition manifest mismatch")
        for series in series_ids:
            if series in completed:
                emit({"status": "reused", **completed[series]})
                continue
            sleeper(1)
            try:
                bundle = acquire(series, key, start=start, end=end)
                info = verify(bundle, series, start, end)
                if len(canonical(bundle)) + 1 > MAX_ARTIFACT_BYTES:
                    raise AcquisitionError("artifact size limit exceeded")
                publish(folder / (series + ".json"), bundle)
                completed[series] = info
                emit({"status": "published", **info})
            except (AcquisitionError, OSError):
                emit({"status": "failed", "series_id": series})
                raise
        summary = {"scope": name, "series": [completed[s] for s in series_ids],
                   "completed": len(completed), "research_accepted": False}
        if not os.path.lexists(summary_path):
            publish(summary_path, summary)
        emit(summary)
        return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--mode", choices=("pilot", "full"), default="pilot")
    args = p.parse_args()
    try:
        run(args.root, os.environ.get("FRED_API_KEY"), args.mode,
            emit=lambda event: print(json.dumps(event), flush=True))
    except (AcquisitionError, OSError) as exc:
        # Avoid printing URLs, credentials, raw provider payloads or tracebacks.
        p.exit(1, "Batch stopped; completed artifacts preserved. "
                 + (str(exc) if isinstance(exc, AcquisitionError) else "Local I/O or lock failure")
                 + "\n")

if __name__ == "__main__":
    main()
