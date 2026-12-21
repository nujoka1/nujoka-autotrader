"""Content-bound synthetic trials; not a strategy engine or signed approval.

Only explicit synthetic RoundTrip tuples are accepted. No caller-controlled
producer, input file path, network access, or historical data reader.
"""
import hashlib
import json
import os
import platform
import re
import stat
from dataclasses import asdict
from decimal import (Context, Decimal, DivisionByZero, InvalidOperation, Overflow,
                     ROUND_HALF_EVEN, localcontext)
from pathlib import Path

from .candidate_spec import candidates, candidate_id
from .cost_accounting import RoundTrip, net_usd
from .development_boundary import guard_root, guard_new_report
from .experiment_registry import canonical, digest, identity
from .outlier_robustness import diagnose
from .process_history import publish
from .trial_registry import register_trial, finish_trial, guard_trial_db, validate_spec, read_trial

SCHEMA = "synthetic_content_binding_v1"
MAX_TRADES = 4096
MAX_REPORT_BYTES = 8 * 1024 * 1024
SOURCE_FILES = (
    "__init__.py", "candidate_spec.py", "cost_accounting.py",
    "development_boundary.py", "experiment_registry.py", "outlier_robustness.py",
    "process_history.py", "trial_binding.py", "trial_registry.py",
)
TRADE_FIELDS = ("units", "entry_fill", "exit_fill", "commission_usd", "financing_usd")
PROTOCOL = {
    "schema": SCHEMA,
    "calculation": "round_trip_net_usd_and_outlier_diagnostics_v1",
    "input_kind": "explicit_synthetic_round_trips",
    "rounding": "ROUND_HALF_EVEN", "decimal_precision": 34,
    "decimal_emin": -999999, "decimal_emax": 999999,
    "decimal_clamp": 0, "decimal_capitals": 1, "decimal_traps": ["DivisionByZero", "InvalidOperation", "Overflow"],
    "seed": 0, "randomness_used": False,
}


def _exact_keys(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError("invalid bound evidence schema")


def _candidate(config):
    for candidate in candidates():
        if canonical(asdict(candidate)) == canonical(config):
            return candidate
    raise ValueError("unknown bound configuration")


def validate_binding(spec):
    """Validate stored evidence shape and internal identities, without file I/O."""
    binding = spec["binding"]
    _exact_keys(binding, ("schema", "configuration", "protocol", "implementation", "input"))
    if binding["schema"] != SCHEMA or canonical(binding["protocol"]) != canonical(PROTOCOL):
        raise ValueError("unsupported binding protocol")
    candidate = _candidate(binding["configuration"])
    if (candidate_id(candidate) != spec["candidate"] or candidate.hypothesis != spec["hypothesis"]
            or identity(binding["configuration"]) != spec["config_sha256"]
            or identity(binding["protocol"]) != spec["protocol_sha256"]
            or identity(binding["implementation"]) != spec["implementation_sha256"]):
        raise ValueError("bound receipt digest or candidate mismatch")
    implementation = binding["implementation"]
    _exact_keys(implementation, ("declared_git_revision", "python", "sources"))
    if (not isinstance(implementation["declared_git_revision"], str)
            or not re.fullmatch(r"[0-9a-f]{40}", implementation["declared_git_revision"])):
        raise ValueError("invalid declared git revision")
    if not isinstance(implementation["python"], str) or not implementation["python"]:
        raise ValueError("invalid Python identity")
    _exact_keys(implementation["sources"], SOURCE_FILES)
    for value in implementation["sources"].values():
        digest(value)
    inputs = binding["input"]
    _exact_keys(inputs, ("sha256", "count"))
    digest(inputs["sha256"])
    if type(inputs["count"]) is not int or not 0 <= inputs["count"] <= MAX_TRADES:
        raise ValueError("invalid bound input count")
    if candidate.name == "cash" and inputs["count"] != 0:
        raise ValueError("cash control cannot contain trades")


def _implementation(revision):
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("invalid declared git revision")
    root = guard_root(Path(__file__).absolute().parent, SOURCE_FILES)
    return {
        # The caller's Git claim is recorded, NOT independently verified.
        "declared_git_revision": revision,
        "python": platform.python_implementation() + " " + platform.python_version(),
        "sources": {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                    for name in SOURCE_FILES},
    }


def _encode_inputs(trades):
    if type(trades) is not tuple or len(trades) > MAX_TRADES:
        raise ValueError("bounded immutable synthetic tuple required")
    rows = []
    for trade in trades:
        if type(trade) is not RoundTrip or type(trade.direction) is not int or trade.direction not in (-1, 1):
            raise ValueError("invalid synthetic trade")
        row = {}
        for key in TRADE_FIELDS:
            value = getattr(trade, key)
            if type(value) is not Decimal or not value.is_finite():
                raise ValueError("finite Decimal input required")
            with localcontext() as context:
                context.capitals = 1
                encoded = str(value)
            if len(encoded) > 128 or abs(value.adjusted()) > 100:
                raise ValueError("synthetic Decimal exceeds fixture bounds")
            row[key] = encoded
        row["direction"] = trade.direction
        rows.append(row)
    return rows


def _decode_inputs(rows):
    if type(rows) is not list or len(rows) > MAX_TRADES:
        raise ValueError("invalid synthetic inputs")
    trades = []
    for row in rows:
        _exact_keys(row, (*TRADE_FIELDS, "direction"))
        if any(type(row[key]) is not str or len(row[key]) > 128 for key in TRADE_FIELDS):
            raise ValueError("invalid synthetic Decimal encoding")
        trades.append(RoundTrip(**{key: Decimal(row[key]) for key in TRADE_FIELDS},
                                direction=row["direction"]))
    result = tuple(trades)
    if canonical(_encode_inputs(result)) != canonical(rows):
        raise ValueError("noncanonical synthetic inputs")
    return result


def _jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _jsonable(val) for key, val in value.items()}
    return value


def _build_report(trial, spec, rows):
    if identity(spec) != trial:
        raise ValueError("receipt identity mismatch")
    binding = spec["binding"]
    if binding["input"] != {"sha256": identity(rows), "count": len(rows)}:
        raise ValueError("synthetic input fingerprint mismatch")
    trades = _decode_inputs(rows)
    # Use a private Decimal context; no caller precision or rounding dependence.
    with localcontext(Context(prec=34, rounding=ROUND_HALF_EVEN, Emin=-999999,
                              Emax=999999, clamp=0, capitals=1, flags=[],
                              traps=[DivisionByZero, InvalidOperation, Overflow])):
        values = tuple(net_usd(trade) for trade in trades)
        diagnostics = _jsonable(diagnose(values)) if values else None
        encoded_values = [str(v) for v in values]
    return {"schema": SCHEMA, "trial": trial, "receipt": spec,
            "synthetic_only": True, "research_accepted": False,
            "trading_authorized": False, "inputs": rows,
            "closed_trades": len(values), "outcomes_usd": encoded_values,
            "diagnostics": diagnostics}


def _report_path(db, trial):
    digest(trial)
    db = guard_trial_db(db)
    name = "synthetic-bound-" + trial + ".json"
    return guard_root(db.parent, (name,)) / name


def _read_report(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_REPORT_BYTES:
            raise ValueError("invalid bound report file")
        data = handle.read(MAX_REPORT_BYTES + 1)
    if len(data) > MAX_REPORT_BYTES:
        raise ValueError("bound report too large")
    return data


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def verify_bound_report(db, trial, spec, expected_sha):
    """Check exact persisted bytes and replay against the admitted receipt."""
    spec = validate_spec(spec)
    if "binding" not in spec:
        raise ValueError("unbound receipt cannot be verified")
    if identity(spec) != trial:
        raise ValueError("receipt identity mismatch")
    digest(expected_sha)
    data = _read_report(_report_path(db, trial))
    if hashlib.sha256(data).hexdigest() != expected_sha:
        raise ValueError("bound report byte checksum mismatch")
    report = json.loads(data, object_pairs_hook=_unique_pairs)
    if not isinstance(report, dict) or "inputs" not in report:
        raise ValueError("invalid bound report")
    implementation = spec["binding"]["implementation"]
    if _implementation(implementation["declared_git_revision"]) != implementation:
        raise ValueError("bound implementation or interpreter changed")
    expected = _build_report(trial, spec, report["inputs"])
    if canonical(report) != canonical(expected):
        raise ValueError("bound report replay mismatch")
    return report


def evaluate_bound_fixture(db, *, attempt, candidate, start, end, declared_git_revision, trades):
    """Bind real synthetic inputs before registration and compute only after it."""
    cid = candidate_id(candidate)
    configuration = asdict(candidate)
    # Date admission precedes source fingerprint reads and fixture inspection.
    spec = validate_spec({"attempt": attempt, "hypothesis": candidate.hypothesis,
                          "candidate": cid, "config_sha256": identity(configuration),
                          "protocol_sha256": identity(PROTOCOL),
                          "implementation_sha256": "0" * 64,
                          "start": start, "end": end})
    db = guard_trial_db(db)
    rows = _encode_inputs(trades)
    implementation = _implementation(declared_git_revision)
    spec["implementation_sha256"] = identity(implementation)
    spec["binding"] = {"schema": SCHEMA, "configuration": configuration,
                       "protocol": dict(PROTOCOL), "implementation": implementation,
                       "input": {"sha256": identity(rows), "count": len(rows)}}
    spec = validate_spec(spec)
    trial = register_trial(db, spec)
    report_path = guard_new_report(_report_path(db, trial))
    try:
        report = _build_report(trial, spec, rows)
        if _implementation(declared_git_revision) != implementation:
            raise ValueError("bound implementation changed during calculation")
    except (Exception, KeyboardInterrupt, SystemExit) as exc:
        guard_new_report(report_path)
        finish_trial(db, trial, "failed" if isinstance(exc, Exception) else "aborted",
                     identity({"trial": trial, "error_type": type(exc).__name__}))
        raise
    # Publication or verification failures are ambiguous: leave pending.
    publish(guard_new_report(report_path), report)
    fd = os.open(report_path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    # Hash what was expected to be published, not arbitrary replacement bytes.
    expected = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8")
    finish_trial(db, trial, "completed", hashlib.sha256(expected).hexdigest())
    return report


def verify_completed_fixture(db, trial):
    """Read-only receipt/outcome and artifact replay; no implicit recovery."""
    spec, outcome = read_trial(db, trial)
    if outcome is None or outcome["status"] != "completed":
        raise ValueError("trial has no completed outcome")
    return verify_bound_report(db, trial, spec, outcome["evidence"])
