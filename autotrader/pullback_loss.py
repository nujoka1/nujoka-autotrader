"""AT-M007 synthetic case: independent sizing and exit behavior retained."""
from dataclasses import dataclass
from hashlib import sha256

from .calendar_qualification import canonical
from .pullback_loss_journal import LOSS_LIMIT, PROTOCOL, LossJournal, LossSnapshot, _token
from .pullback_news import NewsCaseReport, NewsGatedPullbackExecutionCase


@dataclass(frozen=True)
class LossCaseReport(NewsCaseReport):
    loss_policy_sha256: str
    loss_snapshot: LossSnapshot | None
    loss_journal_fault: bool
    case_id: str
    loss_mode: str


class LossGatedPullbackExecutionCase(NewsGatedPullbackExecutionCase):
    """Require a durable reservation before any simulated fill.

    An exit never depends on journal availability. On an accounting failure,
    preserve the simulated close in the report and block future reservations
    until reviewed reconciliation. No broker/execution authority.
    """
    def __init__(self, candidate, costs, timing, timeline, *, journal, case_id):
        super().__init__(candidate,costs,timing,timeline)
        if type(journal) is not LossJournal or not _token(case_id):
            raise ValueError("explicit fixture journal and unique case ID required")
        snap=journal.snapshot()
        if snap.scope_sha256!=super().report().policy_sha256:
            raise ValueError("loss journal policy scope mismatch")
        self._journal,self._case_id,self._mode=journal,case_id,snap.mode
        self._loss_snapshot,self._loss_fault=snap,False

    def _allowed(self, now_ms):
        try:
            reason=self._journal.entry_blocker(self._case_id,now_ms)
            self._loss_snapshot=self._journal.snapshot()
        except Exception:
            self._loss_fault,self._loss_snapshot=True,None
            self._reject("loss_journal_unavailable")
            return False
        if reason:
            self._reject("loss_"+reason)
            return False
        return True

    def _observe_lifecycle(self, event):
        if event is None or self._status!="observing":
            return
        selected=next(v for v in event.variants if v.market_variant==self._candidate.market
                      and v.confirmation_variant==self._candidate.confirmation)
        if (event.status in ("armed","confirmed")
                and selected.status==event.status and not self._allowed(event.asof_ms)):
            return
        super()._observe_lifecycle(event)

    def _pending_observation(self, now_ms):
        return self._allowed(now_ms) and super()._pending_observation(now_ms)

    def _before_fill(self, position):
        try:
            self._journal.reserve(self._case_id,position,self._costs)
            self._loss_snapshot=self._journal.snapshot()
        except Exception:
            self._loss_fault,self._loss_snapshot=True,None
            self._reject("loss_journal_reservation_failed")
            return False
        return True

    def _after_close(self, trade):
        try:
            self._journal.record_close(self._case_id,trade,available_ms=trade.exit_ms)
            self._loss_snapshot=self._journal.snapshot()
        except Exception:
            # Do not undo a close or invent an execution after accounting failure.
            self._loss_fault,self._loss_snapshot=True,None

    def report(self):
        base=super().report()
        identity=sha256(canonical({"protocol":PROTOCOL,"mode":self._mode,
            "loss_limit":LOSS_LIMIT,"input_policy_sha256":base.policy_sha256,
            "reset":"checkpoint_bound_flat_fixture_permit",
            "reserve_before_fill":True,"exit_independent":True})).hexdigest()
        fields=vars(base).copy()
        fields["policy_sha256"]=identity
        return LossCaseReport(**fields,loss_policy_sha256=identity,
                              loss_snapshot=self._loss_snapshot,loss_journal_fault=self._loss_fault,
                              case_id=self._case_id,loss_mode=self._mode)
