"""AT-M006: scheduled-news entry restrictions for isolated synthetic cases.

Own the existing reviewed as-of CalendarTimeline; never accept a caller's
'clear' flag, future payload, broker access or actual release values.
M005 remains a deliberately calendar-unchecked fixture control.
"""
from dataclasses import dataclass
from hashlib import sha256

from .calendar_replay import CalendarTimeline, policy_identity
from .calendar_qualification import canonical
from .momentum_pullback import Setup
from .pullback_execution import CaseReport, PullbackExecutionCase
from .tick_execution import EntryObservation

PROTOCOL = "pullback_calendar_gated_fixture_v1"


@dataclass(frozen=True)
class NewsReceipt:
    stage: str
    asof_ms: int
    observation: EntryObservation

    @property
    def clear(self):
        # Defense in depth: a clear result needs two distinct artifact
        # references and no relevant high-impact event identifiers.
        hashes = self.observation.selected_artifact_sha256s
        return (self.observation.status == "clear" and len(hashes) == 2
                and hashes[0] != hashes[1] and not self.observation.event_ids)


@dataclass(frozen=True)
class NewsCaseReport(CaseReport):
    news_policy_sha256: str
    formation_setup: Setup | None
    formation_news: NewsReceipt | None
    confirmation_news: NewsReceipt | None
    latest_pending_news: NewsReceipt | None
    pending_news_checks: int

    @property
    def news_checked(self):
        return self.formation_news is not None


class NewsGatedPullbackExecutionCase(PullbackExecutionCase):
    """Explicit, reviewed-calendar variant; missing evidence is never clear.

    A selected armed formation must pass the calendar immediately. Failure is
    terminal for this isolated case even if the underlying price-only detector
    later confirms. Only matching later confirmation can advance the entry.
    Recheck pending entry observations, including those before latency. No
    calendar assessment is invoked while exposure is open or exiting.
    """
    def __init__(self, candidate, costs, timing, timeline):
        if type(timeline) is not CalendarTimeline:
            raise ValueError("explicit immutable reviewed CalendarTimeline required")
        super().__init__(candidate, costs, timing)
        self._timeline = timeline
        self._formation_setup = self._formation_news = self._confirmation_news = None
        self._latest_pending_news = None
        self._pending_news_checks = 0

    def _news(self, stage, now_ms):
        try:
            observation = self._timeline.assess(now_ms)
        except (ValueError, TypeError, ArithmeticError, AttributeError, RecursionError):
            observation = EntryObservation("unverified", "calendar_assessment_failed")
        if type(observation) is not EntryObservation:
            observation = EntryObservation("unverified", "invalid_calendar_assessment")
        receipt = NewsReceipt(stage, now_ms, observation)
        if observation.status == "clear" and not receipt.clear:
            receipt = NewsReceipt(stage, now_ms, EntryObservation(
                "unverified", "invalid_clear_evidence",
                observation.selected_artifact_sha256s, observation.event_ids))
        return receipt

    def _reject_news(self, receipt):
        self._reject("news_" + receipt.stage + "_" + receipt.observation.status)

    def _observe_lifecycle(self, event):
        if event is None or self._status != "observing":
            return
        selected = next(v for v in event.variants
                        if v.market_variant == self._candidate.market
                        and v.confirmation_variant == self._candidate.confirmation)
        if event.status == "armed" and selected.status == "armed":
            self._formation_setup = event.setup
            self._formation_news = self._news("formation", event.asof_ms)
            if not self._formation_news.clear:
                self._reject_news(self._formation_news)
        elif event.status == "confirmed" and selected.status == "confirmed":
            if (self._formation_setup != event.setup or self._formation_news is None
                    or not self._formation_news.clear
                    or self._formation_news.asof_ms != event.setup.observed_ms):
                self._reject("news_formation_evidence_missing")
                return
            self._confirmation_news = self._news("confirmation", event.asof_ms)
            if not self._confirmation_news.clear:
                self._reject_news(self._confirmation_news)
                return
            super()._observe_lifecycle(event)
        elif self._formation_setup is not None and self._formation_setup == event.setup:
            # The isolated case cannot revive a failed/expired selected setup
            # or silently replace it with a different later one.
            if event.status in ("cancelled", "expired", "confirmation_rejected", "confirmed"):
                self._reject("selected_setup_" + event.status)

    def _pending_observation(self, now_ms):
        # This hook is called only after accepted input and before any fill,
        # never for exits. Retain bounded stage evidence (not a full event log).
        if self._status != "entry_pending":
            raise RuntimeError("pending news check outside pending entry")
        receipt = self._news("pending", now_ms)
        self._pending_news_checks += 1
        self._latest_pending_news = receipt
        if not receipt.clear:
            self._reject_news(receipt)
            return False
        return True

    def report(self):
        base = super().report()
        policy = policy_identity()
        fields = vars(base).copy()
        fields["policy_sha256"] = sha256(canonical({
            "protocol": PROTOCOL,
            "execution_policy_sha256": base.policy_sha256,
            "calendar_policy_sha256": policy,
            "news_stages": ["formation", "confirmation", "pending"],
            "terminal_formation_rejection": True,
            "protective_exit_independent": True,
        })).hexdigest()
        return NewsCaseReport(
            **fields, news_policy_sha256=policy, formation_setup=self._formation_setup,
            formation_news=self._formation_news, confirmation_news=self._confirmation_news,
            latest_pending_news=self._latest_pending_news,
            pending_news_checks=self._pending_news_checks,
        )
