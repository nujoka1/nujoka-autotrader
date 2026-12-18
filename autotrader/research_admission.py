"""Offline EUR/USD research policy; cannot approve or submit orders."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .candidate_spec import candidates, candidate_id

DEVELOPMENT_START = datetime(2016, 12, 1, tzinfo=timezone.utc)
DEVELOPMENT_END = datetime(2025, 1, 1, tzinfo=timezone.utc)
NEWS_WINDOW = timedelta(minutes=30)
MAX_CALENDAR_AGE = timedelta(hours=24)
RELEVANT_CURRENCIES = frozenset(("EUR", "USD"))


@dataclass(frozen=True)
class ScheduledEvent:
    event_id: str
    currency: str
    impact: str
    scheduled_utc: datetime


@dataclass(frozen=True)
class CalendarSnapshot:
    """Normalized as-of schedule, with externally established provenance.

    Source IDs and hashes are assertions, not proof of source independence,
    authenticity, completeness or historical availability.
    """
    source_id: str
    artifact_sha256: str
    available_utc: datetime
    coverage_start_utc: datetime
    coverage_end_utc: datetime
    events: tuple[ScheduledEvent, ...]


@dataclass(frozen=True)
class NewsAssessment:
    status: str
    reason: str
    event_ids: tuple[str, ...] = ()

    @property
    def trading_authorized(self):
        return False



def normalize_local_time(value, zone_name):
    """Convert a naive wall time with an explicit IANA source timezone.

    Reject nonexistent or ambiguous DST times rather than silently selecting
    an offset. The caller must verify that the source actually uses this zone.
    """
    if (type(value) is not datetime or value.tzinfo is not None
            or value.fold != 0 or type(zone_name) is not str or not zone_name):
        raise ValueError("explicit source timezone and naive wall time required")
    try:
        zone = ZoneInfo(zone_name)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("unknown source timezone") from exc
    possibilities = set()
    for fold in (0, 1):
        converted = value.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        if converted.astimezone(zone).replace(tzinfo=None) == value:
            possibilities.add(converted)
    if len(possibilities) != 1:
        raise ValueError("ambiguous or nonexistent source wall time")
    return possibilities.pop()


def _utc(value):
    return type(value) is datetime and value.tzinfo is timezone.utc


def _token(value):
    return type(value) is str and re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}", value) is not None


def _valid_snapshot(snapshot, now, start, end):
    if type(snapshot) is not CalendarSnapshot:
        return False
    if not _token(snapshot.source_id) or type(snapshot.artifact_sha256) is not str or not re.fullmatch(
            r"[0-9a-f]{64}", snapshot.artifact_sha256):
        return False
    stamps = (snapshot.available_utc, snapshot.coverage_start_utc, snapshot.coverage_end_utc)
    if not all(_utc(t) for t in stamps):
        return False
    if not (DEVELOPMENT_START <= snapshot.available_utc <= now
            and now - snapshot.available_utc <= MAX_CALENDAR_AGE
            and DEVELOPMENT_START <= snapshot.coverage_start_utc <= start
            and end <= snapshot.coverage_end_utc < DEVELOPMENT_END):
        return False
    if type(snapshot.events) is not tuple:
        return False
    identities = set()
    for event in snapshot.events:
        if (type(event) is not ScheduledEvent or not _token(event.event_id)
                or type(event.currency) is not str
                or not re.fullmatch(r"[A-Z]{3}", event.currency)
                or type(event.impact) is not str
                or event.impact not in ("low", "medium", "high")
                or not _utc(event.scheduled_utc)
                or not snapshot.coverage_start_utc <= event.scheduled_utc <= snapshot.coverage_end_utc):
            return False
        key = (event.event_id, event.currency)
        if key in identities:
            return False
        identities.add(key)
    return True


def assess_news(now, first, second):
    """Compare two as-of snapshots for a hypothetical new EUR/USD entry.

    A clear calendar is only a research observation. It says nothing about
    spreads, quotes, unscheduled news, risk or execution permissions.
    The inclusive window deliberately blocks both exact 30-minute boundaries.
    """
    if not _utc(now) or not DEVELOPMENT_START <= now < DEVELOPMENT_END:
        return NewsAssessment("unverified", "outside_development_or_invalid_utc")
    start, end = now - NEWS_WINDOW, now + NEWS_WINDOW
    if not DEVELOPMENT_START <= start <= end < DEVELOPMENT_END:
        return NewsAssessment("unverified", "window_outside_development")
    if not all(_valid_snapshot(s, now, start, end) for s in (first, second)):
        return NewsAssessment("unverified", "invalid_stale_or_incomplete_calendar")
    if first.source_id == second.source_id or first.artifact_sha256 == second.artifact_sha256:
        return NewsAssessment("unverified", "distinct_source_artifacts_required")

    def relevant(snapshot):
        return frozenset(e for e in snapshot.events
                         if e.currency in RELEVANT_CURRENCIES
                         and start <= e.scheduled_utc <= end)

    a, b = relevant(first), relevant(second)
    high = tuple(sorted({e.event_id for e in a | b if e.impact == "high"}))
    if a != b:
        return NewsAssessment("unverified", "calendar_disagreement", high)
    if high:
        return NewsAssessment("blocked", "scheduled_high_impact_event", high)
    return NewsAssessment("clear", "no_agreed_high_impact_event_in_window")


@dataclass(frozen=True)
class ResearchProposal:
    candidate: str
    rationale: str

    @property
    def trading_authorized(self):
        return False


def review_proposal(payload):
    """Strict proposal-only interface; no execution or configuration arguments.

    Returning a proposal only means its shape and candidate ID are supported.
    It grants no permission to run a trial, access data, change parameters or
    submit an order. Rationale is untrusted text, never executable instructions.
    """
    if type(payload) is not dict or set(payload) != {"candidate", "rationale"}:
        raise ValueError("invalid proposal schema")
    candidate, rationale = payload["candidate"], payload["rationale"]
    if type(candidate) is not str or candidate not in {candidate_id(c) for c in candidates()}:
        raise ValueError("unknown candidate")
    if type(rationale) is not str or not rationale.strip() or len(rationale) > 2000:
        raise ValueError("invalid rationale")
    return ResearchProposal(candidate, rationale)
