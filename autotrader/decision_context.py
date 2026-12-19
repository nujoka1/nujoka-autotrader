"""Synthetic offline decision context; no execution authority."""
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
import json

from .market_conditions import (
    MarketConditions, ConditionObservation, EPOCH, START_MS, END_MS,
    POLICY_SHA256,
)
from .market_sessions import SessionClock, SessionLabel
from .calendar_replay import CalendarTimeline, policy_identity
from .tick_execution import EntryObservation


@dataclass(frozen=True)
class DecisionContext:
    asof_ms: int
    conditions: ConditionObservation
    session: SessionLabel
    calendar: EntryObservation
    calendar_policy_sha256: str

    def __post_init__(self):
        if type(self.asof_ms) is not int or not START_MS <= self.asof_ms < END_MS:
            raise ValueError("development decision clock required")
        if (type(self.conditions) is not ConditionObservation
                or self.conditions.asof_ms != self.asof_ms
                or self.conditions.policy_sha256 != POLICY_SHA256):
            raise ValueError("condition clock or policy mismatch")
        if (type(self.session) is not SessionLabel
                or self.session.utc != EPOCH + timedelta(milliseconds=self.asof_ms)):
            raise ValueError("session clock mismatch")
        if (type(self.calendar) is not EntryObservation
                or self.calendar_policy_sha256 != policy_identity()):
            raise ValueError("calendar observation or policy mismatch")

    @property
    def trading_authorized(self):
        return False


def derive_context(asof_ms, *, conditions, sessions, calendar):
    """Invoke upstream engines at one clock; do not accept status strings.

    This establishes consistency of the fixture clock, not authenticity of
    input market events or custodian review records.
    """
    if type(asof_ms) is not int or not START_MS <= asof_ms < END_MS:
        raise ValueError("development decision clock required")
    if (type(conditions) is not MarketConditions
            or type(sessions) is not SessionClock
            or type(calendar) is not CalendarTimeline):
        raise ValueError("typed upstream engines required")
    session = sessions.classify_ms(asof_ms)
    news = calendar.assess(asof_ms)
    observation = conditions.observe(asof_ms)
    return DecisionContext(asof_ms, observation, session, news, policy_identity())
