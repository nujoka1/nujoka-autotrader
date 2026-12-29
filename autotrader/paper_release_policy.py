"""One-case synthetic paper release review, not an execution interlock.

Verify a distinct signed plan and evaluate fixture observations. No latch
mutation, order, broker, historical reader, or permission to run a case.
"""
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import re
import subprocess

from .risk_receipt import _encode
from .risk_gate import Policy, Snapshot, assess
from .supervisor_health import Clock
from .supervisor_channel import ProbeResult
from .supervisor_recovery import RecoveryAssessment
from .pullback_loss_journal import LossSnapshot, Checkpoint, LOSS_LIMIT
from .tick_execution import EntryObservation
from .signed_trial_review import _verify_signature, ED25519_PREFIX

PROTOCOL = "synthetic_paper_release_review_v1"
MAX_PLAN_MS = 60_000  # fixture-only, not a live policy
KEYS = {"protocol", "mode", "case_id", "runtime_sha256",
        "candidate_sha256", "tape_sha256", "implementation_sha256",
        "policy_sha256", "loss_sha256", "trust_sha256", "boot",
        "issued_ms", "expires_ms"}


def identity(value):
    return sha256(_encode(value)).hexdigest()


def _hex(value, length=64):
    if type(value) is not str or not re.fullmatch(f"[0-9a-f]{{{length}}}", value):
        raise ValueError("invalid digest")


def _keys(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise ValueError("unexpected schema")


def _plain(raw):
    # Bounded canonical bytes freeze the externally signed values.
    if type(raw) is not bytes or not 0 < len(raw) <= 16384:
        raise ValueError("invalid envelope size")
    obj = json.loads(raw)
    if _encode(obj) != raw:
        raise ValueError("noncanonical envelope")
    return obj


def signing_bytes(plan):
    return b"NUJOKA-SYNTHETIC-PAPER-RELEASE-REVIEW-V1\x00" + _encode(plan)


def _trust(raw, expected):
    _hex(expected)
    if sha256(raw).hexdigest() != expected:
        raise ValueError("trust checkpoint mismatch")
    trust = _plain(raw)
    _keys(trust, {"protocol", "keys", "revoked"})
    if trust["protocol"] != PROTOCOL:
        raise ValueError("wrong trust protocol")
    _keys(trust["keys"], {"proposer", "reviewer"})
    principals, materials = set(), set()
    for key in trust["keys"].values():
        _keys(key, {"principal", "public_der_hex"})
        principal = key["principal"]
        if type(principal) is not str or not re.fullmatch(r"test-[a-z0-9_-]{1,60}", principal):
            raise ValueError("test principal required")
        material = key["public_der_hex"]
        _hex(material, 88)
        if not material.startswith(ED25519_PREFIX):
            raise ValueError("invalid Ed25519 material")
        if principal in principals or material in materials:
            raise ValueError("signers must be distinct")
        principals.add(principal)
        materials.add(material)
    if trust["revoked"] != []:
        raise ValueError("revoked or invalid fixture trust")
    return trust


@dataclass(frozen=True)
class ReleaseReview:
    status: str
    reason: str
    plan_sha256: str | None = None

    # Eligibility is not authority. Even the positive fixture review stays halted.
    @property
    def paper_authorized(self):
        return False

    @property
    def trading_authorized(self):
        return False

    @property
    def retry_authorized(self):
        return False


def review(envelope, *, expected_plan_sha256, trust, expected_trust_sha256,
           now, observed, case_id, runtime_sha256, candidate_sha256, tape_sha256,
           implementation_sha256, probe, recovery, snapshot, policy, loss, news,
           persistent_halt, prior_attempt):
    """Review exact test-signed plan plus typed, caller-supplied observations.

    Freshness is checked against a supplied clock, not proved by this function.
    The generated simulator adds independent checks. All errors fail closed.
    """
    try:
        data = _plain(envelope)
        _keys(data, {"plan", "signatures"})
        plan = data["plan"]
        _keys(plan, KEYS)
        _hex(expected_plan_sha256)
        if (identity(plan) != expected_plan_sha256
                or plan["protocol"] != PROTOCOL
                or plan["mode"] != "synthetic_paper_only"
                or type(plan["case_id"]) is not str
                or not re.fullmatch(r"fixture-[a-z0-9_-]{1,80}", plan["case_id"])
                or plan["case_id"] != case_id):
            raise ValueError("plan mismatch")
        for key in KEYS:
            if key.endswith("_sha256"):
                _hex(plan[key])
        if (plan["trust_sha256"] != expected_trust_sha256
                or type(trust) is not bytes):
            raise ValueError("trust mismatch")
        keys = _trust(trust, expected_trust_sha256)["keys"]
        _keys(data["signatures"], keys)
        for role, key in keys.items():
            _verify_signature(key["public_der_hex"], data["signatures"][role],
                              signing_bytes(plan))
        if any(plan[key] != value for key, value in (
                ("runtime_sha256", runtime_sha256),
                ("candidate_sha256", candidate_sha256),
                ("tape_sha256", tape_sha256),
                ("implementation_sha256", implementation_sha256))):
            raise ValueError("scope mismatch")
        if (type(now) is not Clock or type(observed) is not Clock
                or now.boot != observed.boot or now.boot != plan["boot"]):
            raise ValueError("boot or clock mismatch")
        issued, expires = plan["issued_ms"], plan["expires_ms"]
        age = now.monotonic_ms - observed.monotonic_ms
        utc_age = now.utc_ms - observed.utc_ms
        if (type(issued) is not int or type(expires) is not int
                or not 0 <= issued <= observed.utc_ms <= now.utc_ms < expires
                or not 0 < expires - issued <= MAX_PLAN_MS
                or not 0 <= age <= 2000 or not 0 <= utc_age <= 2000
                or abs(age - utc_age) > 1000):
            raise ValueError("stale, future or expired review")
        if persistent_halt is not True or prior_attempt is not False:
            raise ValueError("missing halt or prior attempt")
        if (type(probe) is not ProbeResult or probe.reachable is not True
                or probe.healthy is not True or probe.reason != "persistent_halt"):
            raise ValueError("unhealthy supervisor")
        if (type(recovery) is not RecoveryAssessment
                or recovery.status != "synthetic_gross_flat_consistent_halted"
                or recovery.reconciliation_required is not False):
            raise ValueError("exposure unresolved")
        if (type(loss) is not LossSnapshot or type(loss.checkpoint) is not Checkpoint
                or type(loss.loss_latched) is not bool or type(loss.restart_hold) is not bool
                or loss.mode != "two_loss_latch"
                or type(loss.consecutive_losses) is not int
                or not 0 <= loss.consecutive_losses < LOSS_LIMIT
                or type(loss.checkpoint.sequence) is not int or loss.checkpoint.sequence < 0
                or type(loss.closed_count) is not int or loss.closed_count < 0
                or type(loss.last_ms) is not int or loss.last_ms < 0
                or loss.entry_blocker is not None or identity(asdict(loss)) != plan["loss_sha256"]):
            raise ValueError("loss journal blocked or changed")
        _hex(loss.scope_sha256)
        _hex(loss.checkpoint.head_sha256)
        if (type(news) is not EntryObservation or news.status != "clear"
                or len(set(news.selected_artifact_sha256s)) != 2 or news.event_ids):
            raise ValueError("news not clear")
        if (type(policy) is not Policy or policy != Policy()
                or identity(asdict(policy)) != plan["policy_sha256"]
                or type(snapshot) is not Snapshot or snapshot.halted is not True
                or snapshot.now_ms != observed.utc_ms):
            raise ValueError("risk policy or snapshot mismatch")
        # Counterfactual arithmetic only. Never mutate the actual halted snapshot.
        risk = assess(replace(snapshot, halted=False, now_ms=now.utc_ms), policy)
        if risk.allowed is not True:
            raise ValueError("risk denied:" + risk.reason)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError,
            RecursionError, ArithmeticError, OSError, subprocess.SubprocessError) as exc:
        return ReleaseReview("blocked", str(exc)[:128])
    return ReleaseReview("fixture_review_eligible_halted", "all_fixture_checks_met",
                         expected_plan_sha256)
