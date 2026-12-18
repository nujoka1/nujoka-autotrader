"""Offline trial receipts. Not an independently enforced authorization boundary."""
import json
import sqlite3
from contextlib import closing
from datetime import date
from .experiment_registry import canonical, digest, identity

def register_trial(db, spec):
    """Register a unique attempt before running it; duplicate attempts fail."""
    required = {"attempt", "hypothesis", "candidate", "config_sha256",
                "implementation_sha256", "protocol_sha256", "start", "end"}
    if not isinstance(spec, dict) or set(spec) != required:
        raise ValueError("invalid trial schema")
    for key in ("attempt", "hypothesis", "candidate"):
        if not isinstance(spec[key], str) or not spec[key].strip():
            raise ValueError("missing trial identity")
    for key in ("config_sha256", "implementation_sha256", "protocol_sha256"):
        digest(spec[key])
    if not date(2016, 12, 1) <= date.fromisoformat(spec["start"]) < date.fromisoformat(spec["end"]) <= date(2025, 1, 1):
        raise ValueError("outside development period")
    trial = identity(spec)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS trials (id TEXT PRIMARY KEY, attempt TEXT UNIQUE NOT NULL, spec TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS outcomes (id TEXT PRIMARY KEY REFERENCES trials(id), status TEXT NOT NULL, evidence TEXT NOT NULL)")
        conn.execute("INSERT INTO trials VALUES (?, ?, ?)", (trial, spec["attempt"], canonical(spec)))
    return trial

def finish_trial(db, trial, status, evidence_sha256):
    digest(trial)
    digest(evidence_sha256)
    if status not in ("completed", "failed", "aborted"):
        raise ValueError("invalid terminal status")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("INSERT INTO outcomes VALUES (?, ?, ?)", (trial, status, evidence_sha256))
