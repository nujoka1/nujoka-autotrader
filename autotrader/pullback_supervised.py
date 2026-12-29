"""Deny-only synthetic integration of the existing candidate and supervisor."""

from dataclasses import dataclass
from hashlib import sha256

from .calendar_qualification import canonical
from .pullback_loss import LossCaseReport, LossGatedPullbackExecutionCase
from .supervisor_channel import ProbeResult, SupervisorChannel

PROTOCOL = "pullback_supervisor_deny_only_v1"


@dataclass(frozen=True)
class SupervisedCaseReport(LossCaseReport):
    supervisor_probe: ProbeResult | None


class DenyOnlySupervisedPullbackCase(LossGatedPullbackExecutionCase):
    """Probe the independent child at the actual pre-fill boundary.

    The current supervisor has no release protocol. A healthy reply is NOT
    admission. This extension consequently never reserves or opens exposure.
    Historical fixture time and the live process clock remain separate.
    No broker, release, or automatic retry capability is added.
    """

    def __init__(self, candidate, costs, timing, timeline, *, journal, case_id, channel):
        if type(channel) is not SupervisorChannel:
            raise ValueError("explicit independent supervisor channel required")
        self._supervisor = channel
        self._supervisor_probe = None
        super().__init__(candidate, costs, timing, timeline,
                         journal=journal, case_id=case_id)

    def _before_fill(self, position):
        try:
            probe = self._supervisor.check()
            if (type(probe) is not ProbeResult
                    or type(probe.reachable) is not bool
                    or type(probe.healthy) is not bool
                    or probe.healthy and not probe.reachable
                    or type(probe.reason) is not str
                    or not 1 <= len(probe.reason) <= 128):
                raise ValueError("invalid supervisor result")
        except Exception:
            probe = ProbeResult(False, False, "supervisor_probe_failed")
        self._supervisor_probe = probe
        # Do not call the parent's reservation hook. No positive admission or
        # mapping from mere health to authority exists in this protocol.
        self._reject("supervisor_deny_only")
        return False

    def report(self):
        base = super().report()
        fields = vars(base).copy()
        fields["policy_sha256"] = sha256(canonical({
            "protocol": PROTOCOL,
            "input_policy_sha256": base.policy_sha256,
            "positive_admission": False,
        })).hexdigest()
        return SupervisedCaseReport(**fields, supervisor_probe=self._supervisor_probe)
