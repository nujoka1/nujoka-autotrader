"""Synthetic-only dual-signature review evidence, not permission to execute.

The caller supplies a trusted test policy snapshot. The module never loads
private signing keys, connects to a broker, executes a trial, or changes a
trial's terminal outcome. Recording a recommendation is not reconciliation.
"""
import hashlib
import json
import re
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .experiment_registry import canonical, digest, identity
from . import trial_registry as registry

SCHEMA = "synthetic_trial_review_v1"
OPENSSL = "/usr/bin/openssl"
ED25519_PREFIX = "302a300506032b6570032100"
MAX_LIFETIME = timedelta(hours=24)
ACTIONS = {"preregister": "approve_synthetic_registration",
           "review_pending": "recommend_abandon_without_rerun"}
TABLE = """CREATE TABLE reviews (
    id TEXT NOT NULL PRIMARY KEY, nonce TEXT NOT NULL UNIQUE,
    action TEXT NOT NULL, trial TEXT NOT NULL, attempt TEXT NOT NULL,
    start TEXT NOT NULL, end TEXT NOT NULL, scope TEXT NOT NULL,
    recorded_utc TEXT NOT NULL, record TEXT NOT NULL,
    UNIQUE(action, attempt)
)"""
TRIGGERS = (
    ("review_no_update", "CREATE TRIGGER review_no_update BEFORE UPDATE ON reviews "
     "BEGIN SELECT RAISE(ABORT, 'append-only review store'); END"),
    ("review_no_delete", "CREATE TRIGGER review_no_delete BEFORE DELETE ON reviews "
     "BEGIN SELECT RAISE(ABORT, 'append-only review store'); END"),
    ("review_no_replace", "CREATE TRIGGER review_no_replace BEFORE INSERT ON reviews "
     "WHEN EXISTS (SELECT 1 FROM reviews WHERE id=NEW.id OR nonce=NEW.nonce "
     "OR (action=NEW.action AND attempt=NEW.attempt)) "
     "BEGIN SELECT RAISE(ABORT, 'replayed or duplicate review'); END"),
)
LEDGER_SCHEMA = (("table", "reviews", TABLE),
                 *(("trigger", name, statement) for name, statement in TRIGGERS))


def _keys(obj, required):
    if type(obj) is not dict or set(obj) != set(required):
        raise ValueError("invalid synthetic review schema")


def _hex(value, length):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{%d}" % length, value) is None:
        raise ValueError("invalid review hex encoding")
    return value


def _test_principal(value):
    if type(value) is not str or re.fullmatch(r"test-[a-z0-9][a-z0-9_-]{0,58}", value) is None:
        raise ValueError("test-only principal required")


def frozen_criteria():
    """Only synthetic acceptance checks; no real strategy thresholds."""
    return {"schema": "synthetic_review_criteria_v1", "synthetic_only": True,
            "research_accepted": False, "trading_authorized": False,
            "required_checks": ["bound_receipt", "exact_byte_replay", "no_trading"]}


def _validate_policy(policy, criteria):
    _keys(policy, ("schema", "scope", "criteria_sha256", "keys", "revoked"))
    policy = json.loads(canonical(policy))
    if policy["schema"] != SCHEMA:
        raise ValueError("unknown review policy")
    _test_principal(policy["scope"])
    if canonical(criteria) != canonical(frozen_criteria()):
        raise ValueError("synthetic criteria changed")
    if digest(policy["criteria_sha256"]) != identity(criteria):
        raise ValueError("frozen criteria digest mismatch")
    keys = policy["keys"]
    if type(keys) is not dict or not 2 <= len(keys) <= 32:
        raise ValueError("invalid test key registry")
    public_keys, principals = set(), set()
    for key_id, entry in keys.items():
        digest(key_id)
        _keys(entry, ("principal", "role", "public_der_hex"))
        _test_principal(entry["principal"])
        if entry["role"] not in ("proposer", "reviewer"):
            raise ValueError("invalid review role")
        encoded = _hex(entry["public_der_hex"], 88)
        if (not encoded.startswith(ED25519_PREFIX)
                or hashlib.sha256(bytes.fromhex(encoded)).hexdigest() != key_id):
            raise ValueError("invalid Ed25519 public key identity")
        if encoded in public_keys or entry["principal"] in principals:
            raise ValueError("duplicate principal or key")
        public_keys.add(encoded)
        principals.add(entry["principal"])
    revoked = policy["revoked"]
    if (type(revoked) is not list or any(type(key) is not str or key not in keys for key in revoked)
            or sorted(set(revoked)) != revoked):
        raise ValueError("invalid revocation list")
    return policy


def _signers(policy, proposer, reviewer):
    if proposer == reviewer:
        raise ValueError("proposer and reviewer must be distinct")
    for key, role in ((proposer, "proposer"), (reviewer, "reviewer")):
        digest(key)
        if key in policy["revoked"]:
            raise ValueError("review key revoked")
        entry = policy["keys"].get(key)
        if entry is None or entry["role"] != role:
            raise ValueError("unknown signer or wrong review role")
    if policy["keys"][proposer]["principal"] == policy["keys"][reviewer]["principal"]:
        raise ValueError("reviewer cannot be proposer")


def _now():
    return datetime.now(timezone.utc)


def _time_window(issued, expires, now):
    if type(issued) is not str or type(expires) is not str:
        raise ValueError("canonical UTC review timestamps required")
    first, last = registry._timestamp(issued), registry._timestamp(expires)
    if not first <= now < last or last - first > MAX_LIFETIME:
        raise ValueError("review expired, future-dated or excessive lifetime")


def _scope(db, policy):
    # Absolute admitted store path, not a global deployment identity. Moving or
    # copying a receipt to another path does not carry this approval with it.
    return identity({"mode": "synthetic_only", "scope": policy["scope"],
                     "trial_store": str(registry.guard_trial_db(db))})


def _snapshot(db, spec, action):
    snapshot = registry.inspect_attempt(db, spec["attempt"])
    if action == "preregister":
        if snapshot is not None:
            raise ValueError("attempt already registered; no retrospective approval")
        return None
    if (snapshot is None or snapshot["trial"] != identity(spec)
            or snapshot["outcome"] is not None):
        raise ValueError("exact pending receipt required")
    return identity(snapshot)


def draft_claims(db, spec, policy, criteria, *, action, nonce, issued_utc,
                 expires_utc, proposer, reviewer):
    """Build exact claims for external test signers; does not record approval."""
    spec = registry.validate_spec(spec)
    if "binding" not in spec or len(spec["attempt"]) > 128:
        raise ValueError("content-bound synthetic receipt required")
    policy = _validate_policy(policy, criteria)
    if action not in ACTIONS:
        raise ValueError("unknown signed review action")
    _hex(nonce, 32)
    _time_window(issued_utc, expires_utc, _now())
    _signers(policy, proposer, reviewer)
    scope = _scope(db, policy)
    return {"schema": SCHEMA, "synthetic_only": True, "action": action,
            "disposition": ACTIONS[action], "scope_sha256": scope,
            "policy_sha256": identity(policy), "criteria_sha256": identity(frozen_criteria()),
            "trial": identity(spec), "attempt": spec["attempt"], "start": spec["start"],
            "end": spec["end"], "pending_snapshot_sha256": _snapshot(db, spec, action),
            "nonce": nonce, "issued_utc": issued_utc, "expires_utc": expires_utc,
            "proposer": proposer, "reviewer": reviewer}


def signing_bytes(claims):
    """Domain-separated canonical UTF-8 signed by both test identities."""
    return b"NUJOKA-SYNTHETIC-TRIAL-REVIEW-V1\x00" + canonical(claims).encode("utf-8")


def _verify_signature(public_der_hex, signature, message):
    _hex(signature, 128)
    # OS-provided Ed25519 primitive, not custom crypto. No private keys,
    # shell, caller-controlled command arguments, or network.
    with tempfile.TemporaryDirectory(prefix="autotrader-review-") as temp:
        root = Path(temp)
        key, payload, sig = (root / name for name in ("public.der", "claims.bin", "sig.bin"))
        key.write_bytes(bytes.fromhex(public_der_hex))
        payload.write_bytes(message)
        sig.write_bytes(bytes.fromhex(signature))
        result = subprocess.run([OPENSSL, "pkeyutl", "-verify", "-pubin", "-keyform", "DER",
                                 "-inkey", str(key), "-rawin", "-in", str(payload),
                                 "-sigfile", str(sig)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=5, env={"PATH": "/usr/bin:/bin", "LANG": "C"})
        if result.returncode != 0:
            raise ValueError("invalid Ed25519 review signature")


def verify_review(db, spec, policy, criteria, envelope):
    """Verify both signatures against the current test trust-policy snapshot."""
    _keys(envelope, ("claims", "signatures"))
    envelope = json.loads(canonical(envelope))
    claims = envelope["claims"]
    _keys(claims, ("schema", "synthetic_only", "action", "disposition", "scope_sha256",
                   "policy_sha256", "criteria_sha256", "trial", "attempt", "start", "end",
                   "pending_snapshot_sha256", "nonce", "issued_utc", "expires_utc",
                   "proposer", "reviewer"))
    _keys(envelope["signatures"], ("proposer", "reviewer"))
    policy = _validate_policy(policy, criteria)
    expected = draft_claims(db, spec, policy, criteria,
                            **{key: claims[key] for key in
                               ("action", "nonce", "issued_utc", "expires_utc", "proposer", "reviewer")})
    if canonical(claims) != canonical(expected):
        raise ValueError("signed claims do not match current receipt, policy or state")
    for role in ("proposer", "reviewer"):
        _verify_signature(policy["keys"][expected[role]]["public_der_hex"],
                          envelope["signatures"][role], signing_bytes(expected))
    return json.loads(canonical(envelope))


def _ledger(db):
    db = registry.guard_trial_db(db)
    return registry.guard_trial_db(db.with_name(db.name + ".synthetic-review.sqlite3"))


def _ledger_schema(conn, created):
    if created:
        if (conn.execute("PRAGMA user_version").fetchone()[0] != 0
                or conn.execute("SELECT 1 FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'").fetchone()):
            raise ValueError("new review store not empty")
        for _, _, statement in LEDGER_SCHEMA:
            conn.execute(statement)
        conn.execute("PRAGMA user_version=1")
    existing = set(conn.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'"))
    if conn.execute("PRAGMA user_version").fetchone()[0] != 1 or existing != set(LEDGER_SCHEMA):
        raise ValueError("review store schema or append-only guards changed")


def _admit_ledger(conn, scope):
    # Check all date/scope metadata before any record payload access.
    for row in conn.execute("SELECT id,nonce,action,trial,attempt,start,end,scope,recorded_utc FROM reviews"):
        review, nonce, action, trial, attempt, start, end, stored_scope, recorded = row
        registry._interval(start, end)
        digest(review)
        digest(trial)
        _hex(nonce, 32)
        registry._timestamp(recorded)
        if action not in ACTIONS or stored_scope != scope or not isinstance(attempt, str) or not attempt:
            raise ValueError("invalid review store metadata or different scope")


def record_review(db, spec, policy, criteria, envelope):
    """Append a verified review once. No execution or outcome mutation."""
    spec = registry.validate_spec(spec)
    policy = _validate_policy(policy, criteria)
    verified = verify_review(db, spec, policy, criteria, envelope)
    claims = verified["claims"]
    # Bind the audit record to the public policy and criteria; no secrets.
    record = {"envelope": verified, "policy": policy, "criteria": frozen_criteria(),
              "receipt": spec,
              "synthetic_only": True, "execution_authorized": False,
              "trial_outcome_changed": False}
    ledger = _ledger(db)
    created = registry._reserve(ledger)
    with closing(registry._connect(ledger)) as conn:
        registry._begin_write(conn)
        with conn:
            _ledger_schema(conn, created)
            _admit_ledger(conn, claims["scope_sha256"])
            # Recheck freshness and trial snapshot after obtaining write lock.
            # This is NOT atomic against another writer of the trial database.
            now = _now()
            _time_window(claims["issued_utc"], claims["expires_utc"], now)
            if _snapshot(db, spec, claims["action"]) != claims["pending_snapshot_sha256"]:
                raise ValueError("trial state changed during review")
            record["recorded_utc"] = now.isoformat()
            review = identity(record)
            conn.execute("INSERT INTO reviews VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (review, claims["nonce"], claims["action"], claims["trial"], claims["attempt"],
                          claims["start"], claims["end"], claims["scope_sha256"],
                          now.isoformat(), canonical(record)))
    return review


def list_reviews(db, policy, criteria):
    """Read-only, metadata-only audit inventory; not reauthorization."""
    policy = _validate_policy(policy, criteria)
    scope = _scope(db, policy)
    with closing(registry._connect(_ledger(db), readonly=True)) as conn:
        conn.execute("BEGIN")
        with conn:
            _ledger_schema(conn, False)
            _admit_ledger(conn, scope)
            return [dict(zip(("review", "action", "trial", "attempt", "recorded_utc"), row))
                    for row in conn.execute("SELECT id,action,trial,attempt,recorded_utc FROM reviews ORDER BY id")]


def audit_review(db, review, current_policy, criteria):
    """Verify historical signed evidence, never reauthorize an old review.

    Historical signature checking uses the recorded policy/time. The caller's
    current policy is reported separately; neither policy is independently
    authenticated by this synthetic tool.
    """
    digest(review)
    current_policy = _validate_policy(current_policy, criteria)
    scope = _scope(db, current_policy)
    with closing(registry._connect(_ledger(db), readonly=True)) as conn:
        conn.execute("BEGIN")
        with conn:
            _ledger_schema(conn, False)
            _admit_ledger(conn, scope)
            row = conn.execute("SELECT nonce,action,trial,attempt,start,end,scope,recorded_utc,record "
                               "FROM reviews WHERE id=?", (review,)).fetchone()
            if row is None:
                raise ValueError("unknown signed review")
    nonce, action, trial, attempt, start, end, stored_scope, recorded, encoded = row
    record = json.loads(encoded)
    _keys(record, ("envelope", "policy", "criteria", "receipt", "synthetic_only",
                   "execution_authorized", "trial_outcome_changed", "recorded_utc"))
    if (canonical(record) != encoded or identity(record) != review or record["recorded_utc"] != recorded
            or record["synthetic_only"] is not True or record["execution_authorized"] is not False
            or record["trial_outcome_changed"] is not False):
        raise ValueError("review record identity mismatch")
    spec = registry.validate_spec(record["receipt"])
    if ("binding" not in spec or identity(spec) != trial or spec["attempt"] != attempt
            or spec["start"] != start or spec["end"] != end):
        raise ValueError("review receipt identity mismatch")
    policy = _validate_policy(record["policy"], record["criteria"])
    envelope = record["envelope"]
    _keys(envelope, ("claims", "signatures"))
    claims = envelope["claims"]
    _keys(envelope["signatures"], ("proposer", "reviewer"))
    _time_window(claims["issued_utc"], claims["expires_utc"], registry._timestamp(recorded))
    _signers(policy, claims["proposer"], claims["reviewer"])
    pending = claims["pending_snapshot_sha256"]
    if action == "preregister":
        if pending is not None:
            raise ValueError("unexpected pending snapshot")
    else:
        digest(pending)
    expected = {"schema": SCHEMA, "synthetic_only": True, "action": action,
                "disposition": ACTIONS[action], "scope_sha256": stored_scope,
                "policy_sha256": identity(policy), "criteria_sha256": identity(frozen_criteria()),
                "trial": trial, "attempt": attempt, "start": start, "end": end,
                "pending_snapshot_sha256": pending, "nonce": nonce,
                "issued_utc": claims["issued_utc"], "expires_utc": claims["expires_utc"],
                "proposer": claims["proposer"], "reviewer": claims["reviewer"]}
    if _scope(db, policy) != scope or canonical(claims) != canonical(expected):
        raise ValueError("stored signed claims mismatch")
    for role in ("proposer", "reviewer"):
        _verify_signature(policy["keys"][claims[role]]["public_der_hex"],
                          envelope["signatures"][role], signing_bytes(claims))
    return {"review": review, "historical_signatures_verified": True,
            "current_policy_matches": identity(current_policy) == identity(policy),
            "execution_authorized": False, "trial_outcome_changed": False,
            "record": record}
