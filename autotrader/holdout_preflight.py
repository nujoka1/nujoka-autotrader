"""Linux-only qualification of research isolation; never opens market data.

All open probes target explicitly named synthetic canaries. A successful
preflight covers this process, not a different service or historical use.
"""
import errno
import json
import os
import pwd
import stat
from pathlib import Path

RESEARCH_USER = "autotrader-research"
ROOT = Path("/srv/nujoka-autotrader-research")
DEVELOPMENT = ROOT / "data/raw/dukascopy/EURUSD"
RESTRICTED = Path("/srv/nujoka-autotrader-holdout")
LEGACY = Path("/home/nujoka/Projects/nujoka-autotrader/data/raw/dukascopy/EURUSD")
CANARY = ".autotrader-isolation-canary-v1"
CAPABILITY_FIELDS = ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb")


def verify_context(uid, gid, uids, gids, groups, status):
    """Require a single non-root identity with no Linux capabilities."""
    if (type(uid) is not int or uid <= 0 or type(gid) is not int or gid <= 0
            or tuple(uids) != (uid, uid, uid)
            or tuple(gids) != (gid, gid, gid)
            or any(group != gid for group in groups)):
        raise ValueError("unexpected or privileged research identity")
    values = {}
    required = {"NoNewPrivs", *CAPABILITY_FIELDS}
    for line in status.splitlines():
        key, sep, value = line.partition(":")
        if sep and key in required:
            if key in values:
                raise ValueError("duplicate kernel privilege field")
            values[key] = value.strip()
    if set(values) != required or values["NoNewPrivs"] != "1":
        raise ValueError("missing kernel evidence or no-new-privileges disabled")
    for key in CAPABILITY_FIELDS:
        value = values[key]
        if not value or any(ch not in "0123456789abcdefABCDEF" for ch in value):
            raise ValueError("invalid kernel capability field")
        if int(value, 16) != 0:
            raise ValueError("research process has Linux capabilities")


def current_context():
    account = pwd.getpwnam(RESEARCH_USER)
    with Path("/proc/self/status").open(encoding="ascii") as stream:
        status = stream.read()
    verify_context(account.pw_uid, account.pw_gid, os.getresuid(), os.getresgid(),
                   os.getgroups(), status)


def _require_synthetic_path(path):
    if not isinstance(path, Path) or not path.is_absolute() or path.name != CANARY or ".." in path.parts:
        raise ValueError("only absolute synthetic canary paths permitted")


def verify_development_canary(path):
    """Require an empty, readable, operator-owned, nonwritable synthetic regular file."""
    _require_synthetic_path(path)
    # All ancestors inside the development root must be operator-controlled;
    # a separate service identity must not be able to change their bindings.
    if path.resolve(strict=True) != path:
        raise ValueError("development canary path contains an alias")
    for parent in path.parents:
        meta = parent.stat()
        if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0
                or meta.st_mode & 0o022 or os.access(parent, os.W_OK, effective_ids=True)):
            raise ValueError("development canary ancestor is not protected")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    fd = os.open(path, flags)
    try:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != 0
                or meta.st_nlink != 1 or meta.st_mode & 0o022
                or os.access(path, os.W_OK, effective_ids=True)):
            raise ValueError("development canary is not protected")
        if meta.st_size != 0:
            raise ValueError("development canary is not empty")
        # Opening and fstat verify permission and emptiness. Do not read bytes.
    finally:
        os.close(fd)


def verify_denied_canary(path):
    """Accept only a positive kernel permission denial, not a missing marker."""
    _require_synthetic_path(path)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            return
        raise ValueError("canary denial unverified") from exc
    else:
        os.close(fd)
        raise ValueError("restricted synthetic canary is accessible")


def qualify():
    """Run qualification for the fixed production layout, without data reads."""
    current_context()
    # Fixed paths: callers may not point the CLI at historical partitions.
    verify_development_canary(DEVELOPMENT / CANARY)
    verify_denied_canary(RESTRICTED / CANARY)
    verify_denied_canary(LEGACY / CANARY)
    return {
        "protocol": "holdout_isolation_preflight_v1",
        "current_process_identity_verified": True,
        "development_canary_permission_verified": True,
        "restricted_canary_permission_denied": True,
        "legacy_canary_permission_denied": True,
        "operator_canary_existence_attestation_required": True,
        "whole_dataset_provenance_verified": False,
        "research_service_isolation_verified": False,
        "historical_holdout_untouched_verified": False,
        "research_authorized": False,
        "trading_authorized": False,
    }


def main():
    try:
        result = qualify()
    except (OSError, ValueError, KeyError) as exc:
        # Do not log path contents, user data or environment secrets.
        print(json.dumps({"protocol": "holdout_isolation_preflight_v1",
                          "passed": False, "error_type": type(exc).__name__,
                          "research_authorized": False,
                          "trading_authorized": False}), flush=True)
        return 1
    print(json.dumps({"passed": True, **result}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
