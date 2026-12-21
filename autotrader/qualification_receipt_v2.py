"""Content-bound synthetic diagnostics; not a real admission or promotion gate.

Receipts are canonical bytes plus an externally pinned SHA-256, not signatures.
Verification re-executes both audits on explicitly supplied stable snapshots.
Nothing is published, quarantined, loaded for research or authorized here.
"""
import hashlib
import json
import platform
import stat
from importlib.metadata import version
from pathlib import Path

from . import candle_store as candles, data_qualification as source, warehouse_parity
from .development_boundary import development_month, guard_paths, guard_root, path_month
from .experiment_registry import canonical
from .warehouse import sha

SCHEMA = "synthetic_qualification_receipt_v2"
MAX_RECEIPT_BYTES = 8 * 1024 * 1024
CANDLE_NAMES = tuple(f"{period}_{side}.csv" for period in candles.PERIODS for side in candles.SIDES)
SOURCE_KEYS = ("raw_manifest", "raw_csv", "reference_manifest", "reference_csv", "calendar")
PARITY_KEYS = ("raw_manifest", "raw_csv", "warehouse_manifest", "parquet",
               "candle_manifest", *CANDLE_NAMES)
ARTIFACT_KEYS = frozenset(SOURCE_KEYS + PARITY_KEYS)
IMPLEMENTATION_FILES = (
    "__init__.py", "qualification_receipt_v2.py", "data_qualification.py",
    "warehouse_parity.py", "warehouse.py", "price_units.py", "candle_store.py",
    "development_boundary.py", "qdm_bulk.py", "processing_lock.py",
    "experiment_registry.py",
)
RECEIPT_FIELDS = ("schema", "symbol", "start", "end_inclusive", "synthetic_only",
                  "status", "implementation", "artifact_sha256", "source_diagnostics",
                  "transformation_diagnostics", "independent_source_authenticated",
                  "timezone_qualified", "calendar_reconciled", "research_accepted",
                  "trading_authorized")
SOURCE_FALSE = ("independent_source_authenticated", "timezone_qualified",
                "source_count_independently_verified", "calendar_reconciled",
                "warehouse_row_parity_verified", "research_accepted", "trading_authorized")
PARITY_FALSE = ("source_clock_independently_verified", "calendar_reconciled",
                "research_accepted", "trading_authorized")


def _keys(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise ValueError("invalid synthetic qualification receipt schema")


def _implementation():
    root = guard_root(Path(__file__).absolute().parent, IMPLEMENTATION_FILES)
    return {
        "python": platform.python_implementation() + " " + platform.python_version(),
        "pyarrow_distribution": version("pyarrow"),
        "source_sha256": {name: sha(root/name) for name in IMPLEMENTATION_FILES},
    }


def _interval(first, last):
    _, expected_last = development_month(first, last)
    if last != expected_last:
        raise ValueError("explicit inclusive month end required")


def _paths(raw, reference, calendar, parquet, derived, first, last):
    _interval(first, last)
    groups = (
        (raw, {"raw_manifest": "manifest.json", "raw_csv": "ticks.csv"}),
        (reference, {"reference_manifest": "manifest.json", "reference_csv": "ticks-utc.csv"}),
        (calendar, {"calendar": "calendar.json"}),
        (parquet, {"warehouse_manifest": "manifest.json", "parquet": "ticks.parquet"}),
        (derived, {"candle_manifest": "manifest.json", **{name: name for name in CANDLE_NAMES}}),
    )
    roots = []
    paths = {}
    for root, names in groups:
        if not isinstance(root, Path) or path_month(root.absolute()) != first:
            raise ValueError("explicit matching YYYY/MM receipt roots required")
        roots.append(root.absolute())
        paths.update({key: root.absolute()/name for key, name in names.items()})
    if any(a == b or a in b.parents or b in a.parents
           for i, a in enumerate(roots) for b in roots[i+1:]):
        raise ValueError("all five receipt roots must be separate")
    for root, names in groups:
        guard_paths(root, first, tuple(names.values()))
    # All required artifacts must exist before opening any of them. Check
    # physical identities as well as lexical paths (e.g. mount aliases).
    root_ids = set()
    for root in roots:
        info = root.lstat()
        identity = (info.st_dev, info.st_ino)
        if not stat.S_ISDIR(info.st_mode) or identity in root_ids:
            raise ValueError("receipt root alias or invalid directory")
        root_ids.add(identity)
    file_ids = set()
    for path in paths.values():
        info = path.lstat()
        identity = (info.st_dev, info.st_ino)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or identity in file_ids):
            raise ValueError("receipt artifact alias or invalid file")
        file_ids.add(identity)
    return paths


def _synthetic_markers(paths, first, last):
    # Before opening *any* tick/Parquet/candle payload, require both
    # explicitly synthetic evidence markers. These are not origin attestation.
    for key, schema in (("reference_manifest", source.REFERENCE_SCHEMA),
                        ("calendar", source.CALENDAR_SCHEMA)):
        meta, _ = source._metadata(paths[key])
        if (type(meta) is not dict or meta.get("schema") != schema
                or meta.get("provider") != source.PROVIDER
                or meta.get("start") != first.isoformat()
                or meta.get("end_inclusive") != last.isoformat()):
            raise ValueError("explicit synthetic reference and calendar required")


def _snapshot(paths):
    return {key: sha(path) for key, path in paths.items()}


def _validate_hashes(fingerprints):
    _keys(fingerprints, ARTIFACT_KEYS)
    for value in fingerprints.values():
        source._digest(value)


def _check_diagnostics(s, p, fingerprints, first, last):
    _validate_hashes(fingerprints)
    if type(s) is not dict or type(p) is not dict:
        raise ValueError("invalid qualification diagnostics")
    intervals = {"start": first.isoformat(), "end_inclusive": last.isoformat()}
    if (s.get("schema") != source.SCHEMA or s.get("symbol") != "EURUSD"
            or s.get("synthetic_only") is not True
            or p.get("protocol") != "warehouse_candle_parity_v1"
            or any(s.get(k) != v or p.get(k) != v for k, v in intervals.items())):
        raise ValueError("qualification diagnostics identity mismatch")
    if (s.get("status") != "synthetic_consistent" or s.get("issues") != []
            or any(type(s.get(k)) is not int or s[k] != 0 for k in
                   ("missing_open_minutes", "observed_closed_minutes", "exact_duplicate_rows"))
            or s.get("missing_open_intervals") != [] or s.get("closed_tick_intervals") != []):
        raise ValueError("synthetic quarantine review required; no receipt issued")
    if (any(s.get(k) is not True for k in ("raw_structural_verified",
                     "supplied_reference_row_parity", "supplied_calendar_checked"))
            or any(p.get(k) is not True for k in ("raw_parquet_row_parity", "candle_row_parity"))
            or any(s.get(k) is not False for k in SOURCE_FALSE)
            or any(p.get(k) is not False for k in PARITY_FALSE)):
        raise ValueError("invalid diagnostic scope or qualification flags")
    ticks = s.get("ticks")
    if (type(ticks) is not int or ticks <= 0 or type(p.get("ticks")) is not int
            or p["ticks"] != ticks or type(s.get("price_scale")) is not int
            or s["price_scale"] != source.PRICE_SCALE
            or type(s.get("expected_open_minutes")) is not int
            or type(s.get("observed_minutes")) is not int
            or not 0 < s["observed_minutes"] <= ticks
            or s["expected_open_minutes"] != s["observed_minutes"]):
        raise ValueError("qualification count or price scale mismatch")
    counts = p.get("candle_rows")
    _keys(counts, CANDLE_NAMES)
    if any(type(n) is not int or not 0 < n <= ticks for n in counts.values()):
        raise ValueError("invalid candle parity counts")
    if (s.get("fingerprints") != {k: fingerprints[k] for k in SOURCE_KEYS}
            or p.get("fingerprints") != {k: fingerprints[k] for k in PARITY_KEYS}):
        raise ValueError("qualification audits do not bind the same artifact snapshot")


def _encode(value):
    encoded = canonical(value).encode("utf-8")
    if not 0 < len(encoded) <= MAX_RECEIPT_BYTES:
        raise ValueError("qualification receipt exceeds size bound")
    return encoded


def _parse(payload, expected_sha256, first, last):
    _interval(first, last)
    source._digest(expected_sha256)
    if (type(payload) is not bytes or not 0 < len(payload) <= MAX_RECEIPT_BYTES
            or hashlib.sha256(payload).hexdigest() != expected_sha256):
        raise ValueError("qualification receipt fingerprint mismatch")
    try:
        receipt = json.loads(payload, object_pairs_hook=source._unique_pairs)
        encoded = _encode(receipt)
    except (ValueError, UnicodeError, RecursionError, OverflowError) as exc:
        raise ValueError("invalid qualification receipt encoding") from exc
    if payload != encoded:
        raise ValueError("noncanonical qualification receipt")
    _keys(receipt, RECEIPT_FIELDS)
    if (receipt["schema"] != SCHEMA or receipt["symbol"] != "EURUSD"
            or receipt["start"] != first.isoformat() or receipt["end_inclusive"] != last.isoformat()
            or receipt["synthetic_only"] is not True or receipt["status"] != "synthetic_diagnostics_bound"
            or any(receipt[k] is not False for k in ("independent_source_authenticated",
                         "timezone_qualified", "calendar_reconciled", "research_accepted", "trading_authorized"))):
        raise ValueError("invalid qualification receipt scope")
    impl = receipt["implementation"]
    _keys(impl, ("python", "pyarrow_distribution", "source_sha256"))
    if any(type(impl[k]) is not str or not 0 < len(impl[k]) <= 128
           for k in ("python", "pyarrow_distribution")):
        raise ValueError("invalid qualification implementation identity")
    _keys(impl["source_sha256"], IMPLEMENTATION_FILES)
    for value in impl["source_sha256"].values():
        source._digest(value)
    _check_diagnostics(receipt["source_diagnostics"], receipt["transformation_diagnostics"],
                       receipt["artifact_sha256"], first, last)
    return receipt


def _build(raw, reference, calendar, parquet, derived, first, last, *, expected=None):
    paths = _paths(raw, reference, calendar, parquet, derived, first, last)
    _synthetic_markers(paths, first, last)
    implementation = _implementation()
    if expected is not None and implementation != expected["implementation"]:
        raise ValueError("qualification implementation identity changed")
    fingerprints = _snapshot(paths)
    if expected is not None and fingerprints != expected["artifact_sha256"]:
        raise ValueError("qualification artifact snapshot changed")
    s = source.qualify_synthetic_month(raw, reference, calendar, first, last)
    if s.get("status") != "synthetic_consistent":
        raise ValueError("synthetic quarantine review required; no receipt issued")
    p = warehouse_parity.audit_month(raw, parquet, derived, first, last)
    _check_diagnostics(s, p, fingerprints, first, last)
    if (_snapshot(_paths(raw, reference, calendar, parquet, derived, first, last)) != fingerprints
            or _implementation() != implementation):
        raise ValueError("qualification artifacts or implementation changed during audit")
    return _encode({
        "schema": SCHEMA, "symbol": "EURUSD", "start": first.isoformat(),
        "end_inclusive": last.isoformat(), "synthetic_only": True,
        "status": "synthetic_diagnostics_bound", "implementation": implementation,
        "artifact_sha256": fingerprints, "source_diagnostics": s,
        "transformation_diagnostics": p, "independent_source_authenticated": False,
        "timezone_qualified": False, "calendar_reconciled": False,
        "research_accepted": False, "trading_authorized": False,
    })


def issue_synthetic_receipt(raw, reference, calendar, parquet, derived, first, last):
    """Return canonical receipt bytes and SHA-256; do not write a receipt file."""
    payload = _build(raw, reference, calendar, parquet, derived, first, last)
    # Apply the same strict contract as a subsequent verifier.
    digest = hashlib.sha256(payload).hexdigest()
    _parse(payload, digest, first, last)
    return payload, digest


def verify_synthetic_receipt(payload, expected_sha256, raw, reference, calendar,
                             parquet, derived, first, last):
    """Return None only after exact replay; raise on mismatch. Never admit research.

    The expected digest must come from independent trusted custody; a digest
    supplied with untrusted bytes is not origin authentication.
    """
    receipt = _parse(payload, expected_sha256, first, last)
    actual = _build(raw, reference, calendar, parquet, derived, first, last, expected=receipt)
    if actual != payload:
        raise ValueError("qualification receipt replay mismatch")
