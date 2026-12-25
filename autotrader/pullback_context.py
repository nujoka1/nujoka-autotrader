"""AT-M009: an additional synthetic entry-only context hypothesis.

Existing market, calendar, sizing, loss and protective-exit rules are unchanged.
The context stream cannot authorize entries or close existing exposure.
"""
from dataclasses import dataclass
from hashlib import sha256

from .calendar_qualification import canonical
from .cross_market_context import BAR_MS, ContextAssessment, ContextTracker, POLICY_SHA256
from .pullback_loss import LossCaseReport, LossGatedPullbackExecutionCase

PROTOCOL = "pullback_context_gated_fixture_v1"


def policy_identity(base_policy):
    return sha256(canonical({"protocol":PROTOCOL,"input_policy_sha256":base_policy,
        "context_policy_sha256":POLICY_SHA256,"stages":["formation","confirmation","pending"],
        "terminal_rejection":True,"protective_exit_independent":True})).hexdigest()


@dataclass(frozen=True)
class ContextReceipt:
    stage: str
    asof_ms: int
    assessment: ContextAssessment


@dataclass(frozen=True)
class ContextCaseReport(LossCaseReport):
    context_policy_sha256: str
    formation_context: ContextReceipt | None
    confirmation_context: ContextReceipt | None
    latest_pending_context: ContextReceipt | None
    pending_context_checks: int


class ContextGatedPullbackExecutionCase(LossGatedPullbackExecutionCase):
    def __init__(self,candidate,costs,timing,timeline,*,journal,case_id):
        super().__init__(candidate,costs,timing,timeline,journal=journal,case_id=case_id)
        self._context=ContextTracker()
        self._formation_context=self._confirmation_context=self._latest_pending_context=None
        self._pending_context_checks=0

    def update_context(self,bar):
        """An invalid context input latches a fault, never raises into an exit."""
        return self._context.ingest(bar)

    def update_m1(self,bar,*,asof_ms):
        self._context.advance(asof_ms)
        return super().update_m1(bar,asof_ms=asof_ms)

    def update_quote(self,quote,*,account=None):
        self._context.advance(getattr(quote,"available_ms",None))
        return super().update_quote(quote,account=account)

    def advance(self,now_ms):
        self._context.advance(now_ms)
        return super().advance(now_ms)

    def _context_check(self,stage,now,side):
        try:
            a=self._context.assess(now,side)
        except Exception:
            # A broken context provider cannot permit an entry.
            a=ContextAssessment(now,side,now//BAR_MS*BAR_MS,
                                "unverified","context_assessment_failed",0,0,0,())
        receipt=ContextReceipt(stage,now,a)
        if a.status!="aligned":
            self._reject("context_"+stage+"_"+a.status)
        return receipt

    def _observe_lifecycle(self,event):
        # Prior safeguards must pass first. The inherited observer maintains
        # the exact formation/confirmation identity and terminal rejection.
        super()._observe_lifecycle(event)
        if event is None:
            return
        if (self._status=="observing" and event.status=="armed"
                and self._formation_setup==event.setup and self._formation_news is not None
                and self._formation_news.clear):
            self._formation_context=self._context_check("formation",event.asof_ms,event.setup.side)
        elif self._status=="entry_pending" and event.status=="confirmed":
            if (self._formation_context is None or
                    self._formation_context.assessment.status!="aligned" or
                    self._formation_context.asof_ms!=event.setup.observed_ms):
                self._reject("context_formation_evidence_missing")
                return
            self._confirmation_context=self._context_check("confirmation",event.asof_ms,event.setup.side)

    def _pending_observation(self,now_ms):
        if not super()._pending_observation(now_ms):
            return False
        self._pending_context_checks+=1
        self._latest_pending_context=self._context_check("pending",now_ms,self._confirmation.setup.side)
        return self._latest_pending_context.assessment.status=="aligned"

    def report(self):
        base=super().report()
        fields=vars(base).copy()
        fields["policy_sha256"]=policy_identity(base.policy_sha256)
        return ContextCaseReport(**fields,context_policy_sha256=POLICY_SHA256,
            formation_context=self._formation_context,confirmation_context=self._confirmation_context,
            latest_pending_context=self._latest_pending_context,pending_context_checks=self._pending_context_checks)
