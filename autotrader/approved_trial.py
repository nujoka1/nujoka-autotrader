"""Opt-in synthetic signed runner; no historical data or actual trading.

Single dedicated SQLite store, one cooperative Linux lock shared by run and
recovery. An approval is consumed in the same transaction as its reservation
or abandonment. This is not an OS security boundary or a live execution gate.
"""
import fcntl
import hashlib
import json
import os
import stat
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path

from . import signed_trial_review as review, trial_binding as binding, trial_registry as registry
from .candidate_spec import candidate_id
from .development_boundary import guard_root, guard_new_report
from .experiment_registry import canonical, digest, identity

SCHEMA = "synthetic_atomic_approval_v1"
VERSION = 2
ACTIONS = {"authorize_run": "consume_and_reserve",
           "abort_without_publication": "consume_and_abort_no_rerun"}
GATE_FILES = ("approved_trial.py", "signed_trial_review.py")
TABLES = (
    ("runs", """CREATE TABLE runs (
        id TEXT NOT NULL PRIMARY KEY, attempt TEXT NOT NULL UNIQUE,
        start TEXT NOT NULL, end TEXT NOT NULL, registered_utc TEXT NOT NULL,
        scope TEXT NOT NULL, spec TEXT NOT NULL
    )"""),
    ("consumed", """CREATE TABLE consumed (
        nonce TEXT NOT NULL PRIMARY KEY, trial TEXT NOT NULL REFERENCES runs(id),
        action TEXT NOT NULL CHECK(action IN ('authorize_run','abort_without_publication')),
        recorded_utc TEXT NOT NULL, evidence_sha TEXT NOT NULL, record TEXT NOT NULL,
        UNIQUE(trial,action)
    )"""),
    ("terminal", """CREATE TABLE terminal (
        trial TEXT NOT NULL PRIMARY KEY REFERENCES runs(id),
        status TEXT NOT NULL CHECK(status IN ('completed','aborted')),
        evidence_sha TEXT NOT NULL, finished_utc TEXT NOT NULL
    )"""),
)
TRIGGERS = tuple(
    (f"{table}_no_{operation.lower()}",
     f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
     "BEGIN SELECT RAISE(ABORT, 'append-only approved store'); END")
    for table, _ in TABLES for operation in ("UPDATE", "DELETE")
) + (
    ("runs_no_replace", "CREATE TRIGGER runs_no_replace BEFORE INSERT ON runs "
     "WHEN EXISTS (SELECT 1 FROM runs WHERE id=NEW.id OR attempt=NEW.attempt) "
     "BEGIN SELECT RAISE(ABORT, 'duplicate approved trial'); END"),
    ("consumed_no_replace", "CREATE TRIGGER consumed_no_replace BEFORE INSERT ON consumed "
     "WHEN EXISTS (SELECT 1 FROM consumed WHERE nonce=NEW.nonce OR "
     "(trial=NEW.trial AND action=NEW.action)) OR NOT EXISTS (SELECT 1 FROM runs WHERE id=NEW.trial) "
     "BEGIN SELECT RAISE(ABORT, 'duplicate or unknown approval'); END"),
    ("terminal_no_replace", "CREATE TRIGGER terminal_no_replace BEFORE INSERT ON terminal "
     "WHEN EXISTS (SELECT 1 FROM terminal WHERE trial=NEW.trial) OR NOT EXISTS "
     "(SELECT 1 FROM runs WHERE id=NEW.trial) "
     "BEGIN SELECT RAISE(ABORT, 'duplicate or unknown terminal'); END"),
)
DB_SCHEMA = tuple(("table", name, statement) for name, statement in TABLES) + tuple(
    ("trigger", name, statement) for name, statement in TRIGGERS)


def _db(db):
    db = registry.guard_trial_db(db)
    if db.name != registry.APPROVED_STORE_NAME or not db.parent.is_dir():
        raise ValueError("dedicated approved store in existing synthetic root required")
    return db


def _scope(db, policy):
    return identity({"schema": SCHEMA, "scope": policy["scope"], "store": str(_db(db))})


def _gate_sha():
    root = guard_root(Path(__file__).absolute().parent, GATE_FILES)
    return identity({name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                     for name in GATE_FILES})


@contextmanager
def _execution_lock(db):
    db = _db(db)
    path = guard_root(db.parent, (db.name + ".execution.flock",)) / (db.name + ".execution.flock")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_uid != os.geteuid() or info.st_mode & 0o077):
            raise ValueError("invalid approved lock inode")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = path.lstat()
        if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino) or current.st_nlink != 1:
            raise ValueError("approved lock inode changed")
        yield
    finally:
        os.close(fd)  # Never unlink a persistent flock inode.


def _schema(conn, created=False):
    if created:
        if (conn.execute("PRAGMA user_version").fetchone()[0] != 0
                or conn.execute("SELECT 1 FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'").fetchone()):
            raise ValueError("new approved store not empty")
        for _, _, statement in DB_SCHEMA:
            conn.execute(statement)
        conn.execute(f"PRAGMA user_version={VERSION}")
    if (conn.execute("PRAGMA user_version").fetchone()[0] != VERSION
            or set(conn.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'"))
            != set(DB_SCHEMA)):
        raise ValueError("approved store schema mismatch; no migration")


def _admit(conn, scope):
    # Metadata first, across the entire store, before any JSON payload read.
    for trial, attempt, start, end, registered, stored_scope in conn.execute(
            "SELECT id,attempt,start,end,registered_utc,scope FROM runs"):
        registry._interval(start, end)
        digest(trial)
        registry._timestamp(registered)
        if (not isinstance(attempt, str) or not attempt or attempt != attempt.strip()
                or stored_scope != scope):
            raise ValueError("invalid approved store metadata or scope")
    if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("orphan approved evidence")
    for nonce, action, recorded, evidence, registered in conn.execute(
            "SELECT c.nonce,c.action,c.recorded_utc,c.evidence_sha,r.registered_utc "
            "FROM consumed c JOIN runs r ON c.trial=r.id"):
        review._hex(nonce, 32)
        digest(evidence)
        if (action not in ACTIONS or registry._timestamp(recorded) < registry._timestamp(registered)
                or (action == "authorize_run" and recorded != registered)):
            raise ValueError("invalid consumed approval metadata")
    for status, evidence, finished, registered in conn.execute(
            "SELECT t.status,t.evidence_sha,t.finished_utc,r.registered_utc "
            "FROM terminal t JOIN runs r ON t.trial=r.id"):
        digest(evidence)
        if status not in ("completed", "aborted") or registry._timestamp(finished) < registry._timestamp(registered):
            raise ValueError("invalid approved terminal metadata")
    if conn.execute(
            "SELECT 1 FROM runs r LEFT JOIN consumed c ON r.id=c.trial AND c.action='authorize_run' "
            "WHERE c.trial IS NULL LIMIT 1").fetchone():
        raise ValueError("reservation without consumed authorization")
    if conn.execute(
            "SELECT 1 FROM consumed c LEFT JOIN terminal t ON c.trial=t.trial "
            "WHERE c.action='abort_without_publication' AND "
            "(t.trial IS NULL OR t.status!='aborted' OR t.evidence_sha!=c.evidence_sha "
            "OR t.finished_utc!=c.recorded_utc) LIMIT 1").fetchone() or conn.execute(
            "SELECT 1 FROM terminal t LEFT JOIN consumed c ON t.trial=c.trial AND "
            "c.action='abort_without_publication' WHERE t.status='aborted' AND c.trial IS NULL LIMIT 1").fetchone():
        raise ValueError("incomplete recovery transaction")


def _state(conn, spec):
    row = conn.execute("SELECT id,attempt,start,end,registered_utc,spec FROM runs WHERE attempt=?",
                       (spec["attempt"],)).fetchone()
    if row is None:
        return None
    saved = registry._checked_row(row)
    if saved != spec:
        raise ValueError("attempt already reserved for different receipt")
    approval = conn.execute(
        "SELECT nonce,evidence_sha FROM consumed WHERE trial=? AND action='authorize_run'", (row[0],)).fetchone()
    outcome = conn.execute("SELECT status,evidence_sha,finished_utc FROM terminal WHERE trial=?", (row[0],)).fetchone()
    return {"trial": row[0], "attempt": row[1], "registered_utc": row[4],
            "approval_nonce": approval[0], "approval_sha256": approval[1],
            "outcome": list(outcome) if outcome is not None else None}


def inspect(db, spec, policy, criteria):
    spec = registry.validate_spec(spec)
    policy = review._validate_policy(policy, criteria)
    db = _db(db)
    if not db.exists():
        return None
    with closing(registry._connect(db, readonly=True)) as conn:
        conn.execute("BEGIN")
        with conn:
            _schema(conn)
            _admit(conn, _scope(db, policy))
            return _state(conn, spec)


def prepare_spec(*, attempt, candidate, start, end, declared_git_revision, trades):
    """Compute exact synthetic receipt before external signers review it."""
    configuration = asdict(candidate)
    spec = registry.validate_spec({"attempt": attempt, "hypothesis": candidate.hypothesis,
                                   "candidate": candidate_id(candidate),
                                   "config_sha256": identity(configuration),
                                   "protocol_sha256": identity(binding.PROTOCOL),
                                   "implementation_sha256": "0"*64, "start": start, "end": end})
    rows = binding._encode_inputs(trades)
    implementation = binding._implementation(declared_git_revision)
    spec["implementation_sha256"] = identity(implementation)
    spec["binding"] = {"schema": binding.SCHEMA, "configuration": configuration,
                       "protocol": dict(binding.PROTOCOL), "implementation": implementation,
                       "input": {"sha256": identity(rows), "count": len(rows)}}
    return registry.validate_spec(spec)


def _report_path(db, trial):
    digest(trial)
    db = _db(db)
    name = "synthetic-approved-" + trial + ".json"
    return guard_root(db.parent, (name,)) / name


def _stage_path(db, trial):
    report = _report_path(db, trial)
    return guard_root(report.parent, (report.name+".part",)) / (report.name+".part")


def _assert_no_publication(db, trial):
    guard_new_report(_report_path(db, trial))
    guard_new_report(_stage_path(db, trial))


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _publish_report(db, trial, data):
    _assert_no_publication(db, trial)
    stage = _stage_path(db, trial)
    target = _report_path(db, trial)
    # Fixed exclusive staging; any failed publication preserves evidence.
    fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.link(stage, target, follow_symlinks=False)
    stage.unlink()
    _sync_directory(target.parent)


def _claims(db, spec, policy, state, *, action, nonce, issued_utc, expires_utc,
            proposer, reviewer, now):
    if "binding" not in spec or len(spec["attempt"]) > 128:
        raise ValueError("content-bound synthetic receipt required")
    if type(action) is not str or action not in ACTIONS:
        raise ValueError("unknown atomic approval action")
    review._hex(nonce, 32)
    review._time_window(issued_utc, expires_utc, now)
    review._signers(policy, proposer, reviewer)
    if action == "authorize_run":
        if state is not None:
            raise ValueError("attempt already consumed; never rerun")
        snapshot = None
    else:
        if state is None or state["outcome"] is not None:
            raise ValueError("exact pending approved attempt required")
        snapshot = identity(state)
    # Neither action may proceed when any report exists, even incomplete.
    _assert_no_publication(db, identity(spec))
    impl = spec["binding"]["implementation"]
    if binding._implementation(impl["declared_git_revision"]) != impl:
        raise ValueError("bound implementation or interpreter changed")
    return {"schema": SCHEMA, "synthetic_only": True, "action": action,
            "disposition": ACTIONS[action], "scope_sha256": _scope(db, policy),
            "policy_sha256": identity(policy), "criteria_sha256": identity(review.frozen_criteria()),
            "gate_sha256": _gate_sha(), "trial": identity(spec), "attempt": spec["attempt"],
            "start": spec["start"], "end": spec["end"], "pending_snapshot_sha256": snapshot,
            "expected_report": "absent", "nonce": nonce, "issued_utc": issued_utc,
            "expires_utc": expires_utc, "proposer": proposer, "reviewer": reviewer}


def draft_claims(db, spec, policy, criteria, **arguments):
    spec = registry.validate_spec(spec)
    policy = review._validate_policy(policy, criteria)
    return _claims(db, spec, policy, inspect(db, spec, policy, criteria),
                   now=review._now(), **arguments)


def signing_bytes(claims):
    return b"NUJOKA-SYNTHETIC-ATOMIC-APPROVAL-V1\x00" + canonical(claims).encode("utf-8")


def _verify(db, spec, policy, state, envelope, action, now):
    review._keys(envelope, ("claims", "signatures"))
    envelope = json.loads(canonical(envelope))
    claims = envelope["claims"]
    if not isinstance(claims, dict) or claims.get("action") != action:
        raise ValueError("wrong signed atomic approval action")
    review._keys(envelope["signatures"], ("proposer", "reviewer"))
    expected = _claims(db, spec, policy, state, now=now, action=action,
                       **{key: claims[key] for key in ("nonce", "issued_utc", "expires_utc",
                                                     "proposer", "reviewer")})
    if canonical(expected) != canonical(claims):
        raise ValueError("atomic approval claims changed")
    for role in ("proposer", "reviewer"):
        review._verify_signature(policy["keys"][claims[role]]["public_der_hex"],
                                 envelope["signatures"][role], signing_bytes(expected))
    return envelope


def _consume(conn, spec, policy, envelope, now):
    claims = envelope["claims"]
    record = {"schema": SCHEMA, "synthetic_only": True, "envelope": envelope,
              "policy": policy, "criteria": review.frozen_criteria(), "receipt": spec,
              "recorded_utc": now.isoformat(), "trading_authorized": False}
    evidence = identity(record)
    conn.execute("INSERT INTO consumed VALUES (?,?,?,?,?,?)",
                 (claims["nonce"], claims["trial"], claims["action"], now.isoformat(),
                  evidence, canonical(record)))
    return evidence



def _checked_consumption(conn, db, spec, scope, action):
    """Verify stored canonical signed evidence at its historical recorded time."""
    trial = identity(spec)
    row = conn.execute("SELECT nonce,recorded_utc,evidence_sha,record FROM consumed "
                       "WHERE trial=? AND action=?", (trial, action)).fetchone()
    if row is None:
        raise ValueError("missing consumed approval")
    nonce, recorded, evidence, encoded = row
    record = json.loads(encoded)
    review._keys(record, ("schema", "synthetic_only", "envelope", "policy", "criteria",
                          "receipt", "recorded_utc", "trading_authorized"))
    if (canonical(record) != encoded or identity(record) != evidence or record["recorded_utc"] != recorded
            or record["schema"] != SCHEMA or record["synthetic_only"] is not True
            or record["trading_authorized"] is not False or canonical(record["receipt"]) != canonical(spec)):
        raise ValueError("consumed approval identity mismatch")
    policy = review._validate_policy(record["policy"], record["criteria"])
    envelope = record["envelope"]
    review._keys(envelope, ("claims", "signatures"))
    claims = envelope["claims"]
    review._keys(envelope["signatures"], ("proposer", "reviewer"))
    review._signers(policy, claims["proposer"], claims["reviewer"])
    review._time_window(claims["issued_utc"], claims["expires_utc"], registry._timestamp(recorded))
    pending = claims["pending_snapshot_sha256"]
    if action == "authorize_run":
        if pending is not None:
            raise ValueError("unexpected pending snapshot")
    else:
        digest(pending)
        state = _state(conn, spec)
        if state is None or pending != identity({**state, "outcome": None}):
            raise ValueError("stored recovery snapshot mismatch")
    expected = {"schema": SCHEMA, "synthetic_only": True, "action": action,
                "disposition": ACTIONS[action], "scope_sha256": scope,
                "policy_sha256": identity(policy), "criteria_sha256": identity(review.frozen_criteria()),
                "gate_sha256": _gate_sha(), "trial": trial, "attempt": spec["attempt"],
                "start": spec["start"], "end": spec["end"], "pending_snapshot_sha256": pending,
                "expected_report": "absent", "nonce": nonce, "issued_utc": claims["issued_utc"],
                "expires_utc": claims["expires_utc"], "proposer": claims["proposer"],
                "reviewer": claims["reviewer"]}
    if _scope(db, policy) != scope or canonical(claims) != canonical(expected):
        raise ValueError("stored approval claims or gate source changed")
    for role in ("proposer", "reviewer"):
        review._verify_signature(policy["keys"][claims[role]]["public_der_hex"],
                                 envelope["signatures"][role], signing_bytes(expected))
    return evidence


def _admission(db, spec, policy, envelope, action):
    # Caller holds the execution/recovery lock. Preliminary verification avoids
    # creating a DB for bad signatures. Reverify under the write transaction.
    state = inspect(db, spec, policy, review.frozen_criteria())
    verified = _verify(db, spec, policy, state, envelope, action, review._now())
    created = registry._reserve(db) if action == "authorize_run" else False
    with closing(registry._connect(db)) as conn:
        registry._begin_write(conn)
        with conn:
            _schema(conn, created)
            _admit(conn, _scope(db, policy))
            state = _state(conn, spec)
            now = review._now()
            verified = _verify(db, spec, policy, state, verified, action, now)
            # Verification may take time; recheck immediately before mutation.
            now = review._now()
            claims = verified["claims"]
            review._time_window(claims["issued_utc"], claims["expires_utc"], now)
            _assert_no_publication(db, claims["trial"])
            if _gate_sha() != claims["gate_sha256"]:
                raise ValueError("approval gate source changed during verification")
            if action == "authorize_run":
                conn.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                             (claims["trial"], spec["attempt"], spec["start"], spec["end"],
                              now.isoformat(), claims["scope_sha256"], canonical(spec)))
            else:
                if registry._timestamp(state["registered_utc"]) > now:
                    raise ValueError("recovery clock moved backwards")
                _checked_consumption(conn, db, spec, claims["scope_sha256"], "authorize_run")
                # Historical signature recheck can take time; freshness and absence again.
                now = review._now()
                review._time_window(claims["issued_utc"], claims["expires_utc"], now)
                if registry._timestamp(state["registered_utc"]) > now:
                    raise ValueError("recovery clock moved backwards")
                _assert_no_publication(db, claims["trial"])
            evidence = _consume(conn, spec, policy, verified, now)
            if action == "abort_without_publication":
                conn.execute("INSERT INTO terminal VALUES (?,?,?,?)",
                             (claims["trial"], "aborted", evidence, now.isoformat()))
            _admit(conn, _scope(db, policy))
    # Make the directory entry durable before permitting calculation.
    # A sync error after commit is ambiguous and never permits a rerun.
    _sync_directory(db.parent)
    return evidence


def _report(trial, spec, rows, approval_sha):
    result = binding._build_report(trial, spec, rows)
    result["atomic_approval_sha256"] = digest(approval_sha)
    result["approved_synthetic_only"] = True
    return result


def _verify_report(db, spec, approval, expected_sha):
    guard_new_report(_stage_path(db, identity(spec)))
    data = binding._read_report(_report_path(db, identity(spec)))
    if hashlib.sha256(data).hexdigest() != digest(expected_sha):
        raise ValueError("approved report exact byte hash mismatch")
    obj = json.loads(data, object_pairs_hook=binding._unique_pairs)
    impl = spec["binding"]["implementation"]
    if binding._implementation(impl["declared_git_revision"]) != impl:
        raise ValueError("bound implementation or interpreter changed")
    if canonical(obj) != canonical(_report(identity(spec), spec, obj["inputs"], approval)):
        raise ValueError("approved report replay mismatch")
    return obj


def _complete(db, spec, policy, approval, evidence, gate_sha):
    with closing(registry._connect(db)) as conn:
        registry._begin_write(conn)
        with conn:
            _schema(conn)
            _admit(conn, _scope(db, policy))
            state = _state(conn, spec)
            if state is None or state["outcome"] is not None or state["approval_sha256"] != approval:
                raise ValueError("approved trial pending identity changed")
            if _gate_sha() != gate_sha:
                raise ValueError("approval gate source changed")
            if _checked_consumption(conn, db, spec, _scope(db, policy), "authorize_run") != approval:
                raise ValueError("approval evidence changed")
            _verify_report(db, spec, approval, evidence)
            now = review._now()
            if now < registry._timestamp(state["registered_utc"]):
                raise ValueError("completion clock moved backwards")
            conn.execute("INSERT INTO terminal VALUES (?,?,?,?)",
                         (identity(spec), "completed", evidence, now.isoformat()))


def evaluate(db, spec, trades, policy, criteria, envelope):
    """Consume signed approval and run exactly once (synthetic inputs only)."""
    spec = registry.validate_spec(spec)
    policy = review._validate_policy(policy, criteria)
    if "binding" not in spec:
        raise ValueError("content-bound synthetic receipt required")
    rows = binding._encode_inputs(trades)
    if spec["binding"]["input"] != {"sha256": identity(rows), "count": len(rows)}:
        raise ValueError("approved synthetic input fingerprint mismatch")
    db = _db(db)
    with _execution_lock(db):
        # Detach external envelope once; the consumption record matches it.
        envelope = json.loads(canonical(envelope))
        approval = _admission(db, spec, policy, envelope, "authorize_run")
        # Every exception after this commit leaves consumed + pending. No rerun.
        trial = identity(spec)
        impl = spec["binding"]["implementation"]
        if (_gate_sha() != envelope["claims"]["gate_sha256"]
                or binding._implementation(impl["declared_git_revision"]) != impl):
            raise ValueError("approved source changed before calculation")
        report = _report(trial, spec, rows, approval)
        data = (json.dumps(report, indent=2, allow_nan=False)+"\n").encode("utf-8")
        _publish_report(db, trial, data)
        _complete(db, spec, policy, approval, hashlib.sha256(data).hexdigest(),
                  envelope["claims"]["gate_sha256"])
        return report


def abort_pending(db, spec, policy, criteria, envelope):
    """Consume a fresh explicit abandonment approval, only with no report."""
    spec = registry.validate_spec(spec)
    policy = review._validate_policy(policy, criteria)
    db = _db(db)
    with _execution_lock(db):
        return _admission(db, spec, policy, envelope, "abort_without_publication")


def verify_completed(db, spec, policy, criteria):
    """Read-only replay of a completed synthetic report at its pinned source."""
    spec = registry.validate_spec(spec)
    policy = review._validate_policy(policy, criteria)
    db = _db(db)
    with closing(registry._connect(db, readonly=True)) as conn:
        conn.execute("BEGIN")
        with conn:
            _schema(conn)
            scope = _scope(db, policy)
            _admit(conn, scope)
            state = _state(conn, spec)
            if state is None or state["outcome"] is None or state["outcome"][0] != "completed":
                raise ValueError("no completed approved trial")
            approval = _checked_consumption(conn, db, spec, scope, "authorize_run")
            return _verify_report(db, spec, approval, state["outcome"][1])


def verify_aborted(db, spec, policy, criteria):
    """Read-only verification of both consumed approvals and absent publication."""
    spec = registry.validate_spec(spec)
    policy = review._validate_policy(policy, criteria)
    db = _db(db)
    with closing(registry._connect(db, readonly=True)) as conn:
        conn.execute("BEGIN")
        with conn:
            _schema(conn)
            scope = _scope(db, policy)
            _admit(conn, scope)
            state = _state(conn, spec)
            if state is None or state["outcome"] is None or state["outcome"][0] != "aborted":
                raise ValueError("no aborted approved trial")
            _checked_consumption(conn, db, spec, scope, "authorize_run")
            evidence = _checked_consumption(conn, db, spec, scope, "abort_without_publication")
            if evidence != state["outcome"][1]:
                raise ValueError("recovery terminal evidence mismatch")
            _assert_no_publication(db, identity(spec))
            return state
