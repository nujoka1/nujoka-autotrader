"""One-shot, synthetic-only pullback runtime with mandatory durable denial.

No caller-supplied market stream, strategy selection, automatic resume,
positive admission or broker interface. A provisioned root is single-use.
"""
import hashlib
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .market_conditions import TimedQuote
from .momentum_pullback import CompletedMid
from .pullback_denial import (DenialStore, PersistentDenyOnlyPullbackCase,
                              _directory, _encode, _read, _write, _probe)
from .pullback_loss import LossGatedPullbackExecutionCase
from .pullback_loss_journal import LossJournal, _digest
from .pullback_research_protocol import PRIMARY, SCENES, SCENARIOS, identity, specification
from .pullback_research_tapes import generate
from .pullback_research import _account
from .supervisor_channel import SupervisorChannel, ProbeResult
from .pullback_supervised import PROTOCOL as SUPERVISED
from .pullback_denial import PROTOCOL as DENIAL

PROTOCOL = "pullback_one_shot_runtime_v2"
DENIAL_FLAGS = {"trading_authorized": False, "retry_authorized": False,
                "order_state": "no_order_created"}


def _sha(value):
    return hashlib.sha256(_encode(value)).hexdigest()


def _root(path):
    root = Path(path).absolute()
    if root.resolve() != root:
        raise ValueError("stable nonsymlink runtime path required")
    return root


def _binding(root, fd):
    s = os.fstat(fd)
    return {"path": str(root), "device": s.st_dev, "inode": s.st_ino}


def _indices(scene, scenario):
    if (type(scene) is not int or not 0 <= scene < len(SCENES)
            or type(scenario) is not int or not 0 <= scenario < len(SCENARIOS)):
        raise ValueError("registered generated fixture required")
    return SCENES[scene], SCENARIOS[scenario]


def _snapshot(journal):
    if type(journal) is not LossJournal:
        raise ValueError("explicit fixture loss journal required")
    snap = journal.snapshot()
    if snap.active_case_id is not None:
        raise ValueError("unresolved loss reservation")
    return asdict(snap)


def _journal_context(journal):
    return {"loss_snapshot": _snapshot(journal),
            "loss_storage": journal.storage_identity()}


def _check_journal(journal, plan):
    if _encode(_journal_context(journal)) != _encode({
            "loss_snapshot": plan["loss_snapshot"], "loss_storage": plan["loss_storage"]}):
        raise ValueError("loss journal checkpoint or storage identity changed")


def _policy(tape, scenario, journal):
    base = LossGatedPullbackExecutionCase(
        PRIMARY, scenario.costs, scenario.timing, tape.timeline,
        journal=journal, case_id="runtime-policy-preview").report().policy_sha256
    sup = _sha({"protocol": SUPERVISED, "input_policy_sha256": base,
                "positive_admission": False})
    return _sha({"protocol": DENIAL, "input_policy_sha256": sup,
                 "positive_admission": False})


def provision(root, *, scene, scenario, journal):
    """Freeze one generated fixture plan. Return digest for external retention.

    Explicit provisioning only; never called by run or recovery. A digest is
    consistency evidence, not independent authorization.
    """
    root = _root(root)
    sc, cfg = _indices(scene, scenario)
    with _directory(root) as fd:
        if os.listdir(fd):
            raise ValueError("fresh private runtime directory required")
        context = _journal_context(journal)
        tape = generate(sc, cfg)
        plan = {"protocol": PROTOCOL, **DENIAL_FLAGS, "binding": _binding(root, fd),
                "scene": scene, "scenario": scenario,
                "specification_sha256": identity(specification()),
                "tape_sha256": tape.sha256,
                "policy_sha256": _policy(tape, cfg, journal),
                **context}
        _check_journal(journal, plan)
        _write(fd, "plan.json", plan)
        return _sha(plan)


def _plan(root, fd, expected):
    if not _digest(expected):
        raise ValueError("externally retained plan digest required")
    plan = _read(fd, "plan.json")
    keys = {"protocol", *DENIAL_FLAGS, "binding", "scene", "scenario",
            "specification_sha256", "tape_sha256", "policy_sha256", "loss_snapshot", "loss_storage"}
    if (type(plan) is not dict or set(plan) != keys or _sha(plan) != expected
            or plan["protocol"] != PROTOCOL
            or any(_encode(plan[k]) != _encode(v) for k, v in DENIAL_FLAGS.items())
            or plan["binding"] != _binding(root, fd)
            or plan["specification_sha256"] != identity(specification())
            or not _digest(plan["tape_sha256"]) or not _digest(plan["policy_sha256"])):
        raise ValueError("runtime plan mismatch")
    storage = plan["loss_storage"]
    if (type(storage) is not dict
            or set(storage) != {"path", "device", "inode", "owner_lock_device", "owner_lock_inode"}
            or type(storage["path"]) is not str
            or not Path(storage["path"]).is_absolute()
            or any(type(storage[k]) is not int or storage[k] < 0 for k in
                   ("device", "inode", "owner_lock_device", "owner_lock_inode"))):
        raise ValueError("invalid loss storage binding")
    _indices(plan["scene"], plan["scenario"])
    return plan


def _case_id(expected):
    return "runtime-" + expected


def _begin(expected):
    return {"protocol": PROTOCOL, **DENIAL_FLAGS, "plan_sha256": expected,
            "case_id": _case_id(expected), "state": "blocked_before_evaluation"}


def _claim_name(expected):
    return hashlib.sha256(_case_id(expected).encode()).hexdigest()


@dataclass(frozen=True)
class RuntimeResult:
    status: str
    case_id: str | None = None
    reason: str | None = None

    @property
    def trading_authorized(self):
        return False

    @property
    def retry_authorized(self):
        return False


def _check_report(report, plan, expected):
    if (report.case_id != _case_id(expected)
            or report.policy_sha256 != plan["policy_sha256"]
            or report.position is not None or report.trade is not None
            or report.exit_request is not None or report.trading_authorized
            or report.loss_journal_fault):
        raise ValueError("unexpected execution state")


def run(root, *, expected_plan_sha256, journal, channel):
    """Claim once before generating/evaluating events; never resume an attempt.

    Exceptions leave the exclusive claim intact for read-only recovery.
    """
    root = _root(root)
    if type(channel) is not SupervisorChannel:
        raise ValueError("explicit independent supervisor channel required")
    expected = expected_plan_sha256
    with _directory(root) as fd:
        plan = _plan(root, fd, expected)
        if set(os.listdir(fd)) != {"plan.json"}:
            raise ValueError("runtime already used")
        _check_journal(journal, plan)
        os.mkdir("attempt", 0o700, dir_fd=fd)
        os.fsync(fd)
        with _directory("attempt", parent=fd) as attempt:
            begin = _begin(expected)
            _write(attempt, "begin.json", begin)
            scene, cfg = _indices(plan["scene"], plan["scenario"])
            tape = generate(scene, cfg)
            if tape.sha256 != plan["tape_sha256"]:
                raise ValueError("generated tape changed")
            _check_journal(journal, plan)
            case = PersistentDenyOnlyPullbackCase(
                PRIMARY, cfg.costs, cfg.timing, tape.timeline, journal=journal,
                case_id=_case_id(expected), channel=channel, denial_store=DenialStore(root))
            report = case.report()
            _check_report(report, plan, expected)
            count = 0
            for event in tape.events:
                _check_journal(journal, plan)
                if type(event) is CompletedMid:
                    report = case.update_m1(event, asof_ms=event.available_ms)
                elif type(event) is TimedQuote:
                    report = case.update_quote(event, account=_account(event.available_ms))
                else:
                    raise ValueError("unexpected generated event")
                count += 1
                _check_report(report, plan, expected)
                if report.status == "entry_rejected":
                    break
            _check_journal(journal, plan)
            if report.status == "entry_rejected":
                if report.supervisor_probe is None and report.reason != "denial_evidence_unavailable":
                    state = "rejected_before_supervisor"
                    if set(os.listdir(fd)) != {"plan.json", "attempt"}:
                        raise ValueError("unexpected pre-fill receipt")
                elif (report.reason == "supervisor_deny_only"
                      and DenialStore(root).recover(report.case_id, report.policy_sha256).status
                      == "DENIED_RECORDED"):
                    state = "rejected_by_supervisor"
                else:
                    raise ValueError("supervisor denial evidence incomplete")
            elif report.status in ("observing", "entry_pending") and report.supervisor_probe is None:
                state = "no_entry_at_fixture_end"
                if set(os.listdir(fd)) != {"plan.json", "attempt"}:
                    raise ValueError("unexpected pre-fill receipt")
            else:
                raise ValueError("unexpected final runtime status")
            receipt = {**begin, "state": state, "begin_sha256": _sha(begin),
                       "policy_sha256": report.policy_sha256, "reason": report.reason,
                       "events_processed": count,
                       "risk_allowed": None if report.sizing is None else report.sizing.risk.allowed,
                       "probe": None if report.supervisor_probe is None else _probe(report.supervisor_probe)}
            _write(attempt, "terminal.json", {"payload": receipt, "sha256": _sha(receipt)})
            return RuntimeResult(state, report.case_id, report.reason)


def recover(root, *, expected_plan_sha256):
    """Read-only classification; all even completed states forbid restart."""
    expected = expected_plan_sha256
    try:
        root = _root(root)
        with _directory(root) as fd:
            plan = _plan(root, fd, expected)
            begin = _begin(expected)
            root_files = set(os.listdir(fd))
            with _directory("attempt", parent=fd) as attempt:
                files = set(os.listdir(attempt))
                if files not in ({"begin.json"}, {"begin.json", "terminal.json"}):
                    raise ValueError("ambiguous attempt")
                if _encode(_read(attempt, "begin.json")) != _encode(begin):
                    raise ValueError("begin mismatch")
                if files == {"begin.json"}:
                    return RuntimeResult("interrupted_blocked", _case_id(expected))
                envelope = _read(attempt, "terminal.json")
                if (type(envelope) is not dict or set(envelope) != {"payload", "sha256"}
                        or _sha(envelope["payload"]) != envelope["sha256"]):
                    raise ValueError("terminal checksum mismatch")
                row = envelope["payload"]
                state = row["state"]
                if (set(row) != {*begin, "begin_sha256", "policy_sha256", "reason",
                                 "events_processed", "risk_allowed", "probe"}
                        or any(_encode(row[k]) != _encode(v) for k, v in begin.items() if k != "state")
                        or row["begin_sha256"] != _sha(begin)
                        or row["policy_sha256"] != plan["policy_sha256"]
                        or type(row["reason"]) is not str or not 1 <= len(row["reason"]) <= 128
                        or type(row["events_processed"]) is not int or not 1 <= row["events_processed"] <= 10000
                        or row["risk_allowed"] is not None and type(row["risk_allowed"]) is not bool):
                    raise ValueError("terminal binding mismatch")
                if state == "rejected_by_supervisor":
                    if (root_files != {"plan.json", "attempt", _claim_name(expected)}
                            or row["reason"] != "supervisor_deny_only"
                            or row["risk_allowed"] is not True
                            or _probe(ProbeResult(**row["probe"])) != row["probe"]
                            or DenialStore(root).recover(_case_id(expected), plan["policy_sha256"]).status
                            != "DENIED_RECORDED"):
                        raise ValueError("supervisor evidence mismatch")
                    with _directory(_claim_name(expected), parent=fd) as denial:
                        if _read(denial, "denied.json")["probe"] != row["probe"]:
                            raise ValueError("probe binding mismatch")
                elif state in ("rejected_before_supervisor", "no_entry_at_fixture_end"):
                    if (root_files != {"plan.json", "attempt"} or row["probe"] is not None
                            or row["reason"] in ("supervisor_deny_only", "denial_evidence_unavailable")):
                        raise ValueError("unexpected supervisor evidence")
                else:
                    raise ValueError("invalid terminal state")
                return RuntimeResult(state, _case_id(expected), row["reason"])
    except (OSError, ValueError, TypeError, KeyError, RecursionError, AttributeError):
        return RuntimeResult("missing_or_ambiguous_blocked")
