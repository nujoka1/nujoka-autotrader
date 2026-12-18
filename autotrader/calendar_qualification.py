"""Reviewed, point-in-time macro schedule artifact qualification.

Pure and offline. Review receipts must come from an independent trusted
custodian, not the calendar payload or an LLM. This module validates binding
and chronology; it cannot prove that historical source evidence is authentic.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from types import MappingProxyType

from .research_admission import (
    CalendarSnapshot, ScheduledEvent, NewsAssessment, assess_news,
    normalize_local_time, DEVELOPMENT_START, DEVELOPMENT_END,
    NEWS_WINDOW, MAX_CALENDAR_AGE,
)

PROTOCOL = "macro_schedule_qualification_v1"
MAX_ARTIFACT_BYTES = 2 * 1024 * 1024
MAX_EVENTS = 2000
# Proposed fixed scope for research, not a provider's completeness guarantee
# or a calibrated ranking of event impact.
FAMILIES = MappingProxyType({
    "usd-payrolls": "USD",
    "usd-cpi": "USD",
    "usd-policy-decision": "USD",
    "usd-gdp": "USD",
    "eur-employment": "EUR",
    "eur-inflation": "EUR",
    "eur-policy-decision": "EUR",
    "eur-gdp": "EUR",
})
COVERAGE = tuple(sorted(FAMILIES))


@dataclass(frozen=True)
class SourceReview:
    """Out-of-band custodian record; never deserialize it from provider data.

    Hashes of the original archive, historical availability proof, rights
    evidence and review receipt are references to independently kept evidence.
    This function verifies the normalized artifact hash, not those originals.
    """
    source_id: str
    publisher_id: str
    lineage_id: str
    normalized_sha256: str
    original_sha256: str
    historical_availability_sha256: str
    rights_evidence_sha256: str
    review_receipt_sha256: str
    reviewer_id: str
    verified_available_utc: datetime
    coverage_complete: bool
    rights_approved: bool


def _token(value):
    return type(value) is str and re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}",value) is not None


def _digest(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}",value) is not None


def _in_development(value):
    return (type(value) is datetime and value.tzinfo is timezone.utc
            and DEVELOPMENT_START <= value < DEVELOPMENT_END)


def _window(now):
    if not _in_development(now):
        raise ValueError("outside development or invalid UTC")
    start,end=now-NEWS_WINDOW,now+NEWS_WINDOW
    if not (_in_development(start) and _in_development(end)):
        raise ValueError("calendar window outside development")
    return start,end


def _utc_stamp(value):
    if type(value) is not str or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z",value):
        raise ValueError("exact UTC second timestamp required")
    stamp=datetime.fromisoformat(value[:-1]).replace(tzinfo=timezone.utc)
    if not _in_development(stamp):
        raise ValueError("timestamp outside development")
    return stamp


def _wall_stamp(value):
    if type(value) is not str or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}",value):
        raise ValueError("exact original local wall timestamp required")
    return datetime.fromisoformat(value)


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")


def _unique(pairs):
    value={}
    for key,item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key")
        value[key]=item
    return value


def _constant(_):
    raise ValueError("invalid JSON constant")


def _schema(value,keys):
    if type(value) is not dict or set(value)!=set(keys):
        raise ValueError("unexpected calendar schema")


def _review(review,now):
    if type(review) is not SourceReview:
        raise ValueError("external source review required")
    if not all(_token(v) for v in (review.source_id,review.publisher_id,
                                   review.lineage_id,review.reviewer_id)):
        raise ValueError("invalid source review identity")
    if not all(_digest(v) for v in (review.normalized_sha256,review.original_sha256,
                                    review.historical_availability_sha256,
                                    review.rights_evidence_sha256,review.review_receipt_sha256)):
        raise ValueError("invalid source review evidence")
    if review.coverage_complete is not True or review.rights_approved is not True:
        raise ValueError("coverage or rights not approved")
    if (not _in_development(review.verified_available_utc)
            or not review.verified_available_utc <= now
            or now-review.verified_available_utc>MAX_CALENDAR_AGE):
        raise ValueError("unavailable or stale source review")


def qualify_snapshot(artifact,review,now):
    """Validate the exact approved normalized artifact and timestamps.

    Only the normalized bytes are passed here; raw source archives and
    external evidence remain custodian-controlled. Never infer publication
    precision from observation dates or a modern retrospective calendar.
    """
    start,end=_window(now)
    _review(review,now)
    if type(artifact) is not bytes or not 0<len(artifact)<=MAX_ARTIFACT_BYTES:
        raise ValueError("invalid normalized artifact size or type")
    digest=hashlib.sha256(artifact).hexdigest()
    if digest!=review.normalized_sha256:
        raise ValueError("normalized artifact hash mismatch")
    try:
        payload=json.loads(artifact.decode("utf-8"),object_pairs_hook=_unique,parse_constant=_constant)
        if canonical(payload)!=artifact:
            raise ValueError("noncanonical normalized artifact")
    except (UnicodeError,RecursionError,OverflowError) as exc:
        raise ValueError("invalid normalized artifact") from exc
    _schema(payload,("protocol","source_id","available_utc","coverage_start_utc",
                     "coverage_end_utc","covered_families","events"))
    if (payload["protocol"]!=PROTOCOL or payload["source_id"]!=review.source_id
            or payload["covered_families"]!=list(COVERAGE)):
        raise ValueError("source, protocol or coverage catalog mismatch")
    available=_utc_stamp(payload["available_utc"])
    lo,hi=(_utc_stamp(payload[key]) for key in ("coverage_start_utc","coverage_end_utc"))
    if available!=review.verified_available_utc or not lo<=start<=end<=hi:
        raise ValueError("unverified availability or incomplete coverage window")
    events=payload["events"]
    if type(events) is not list or len(events)>MAX_EVENTS:
        raise ValueError("invalid calendar event count")
    result=[]
    seen=set()
    for item in events:
        _schema(item,("event_id","family","currency","wall_time","source_timezone","scheduled_utc"))
        family=item["family"]
        event_id=item["event_id"]
        if (type(family) is not str or family not in FAMILIES
                or item["currency"]!=FAMILIES[family] or not _token(event_id)
                or not event_id.startswith(family+":") or len(event_id)<=len(family)+1
                or event_id in seen):
            raise ValueError("invalid, duplicate or uncatalogued event")
        seen.add(event_id)
        stamp=_utc_stamp(item["scheduled_utc"])
        zone=item["source_timezone"]
        if type(zone) is not str or not 0<len(zone)<=128:
            raise ValueError("invalid source timezone")
        if (not lo<=stamp<=hi
                or normalize_local_time(_wall_stamp(item["wall_time"]),zone)!=stamp):
            raise ValueError("schedule timestamp mismatch")
        # All tracked event families are designated high impact by the draft
        # policy. Artifact-supplied impact or actual/forecast values are forbidden.
        result.append(ScheduledEvent(event_id,item["currency"],"high",stamp))
    return CalendarSnapshot(review.source_id,digest,available,lo,hi,tuple(result))


def assess_reviewed_news(now,first_artifact,first_review,second_artifact,second_review):
    """Fail closed if reviewed evidence is missing, late, shared or inconsistent."""
    try:
        _window(now)
        _review(first_review,now)
        _review(second_review,now)
        for field in ("source_id","publisher_id","lineage_id","normalized_sha256",
                      "original_sha256","historical_availability_sha256","review_receipt_sha256"):
            if getattr(first_review,field)==getattr(second_review,field):
                return NewsAssessment("unverified","independent_reviewed_sources_required")
        first=qualify_snapshot(first_artifact,first_review,now)
        second=qualify_snapshot(second_artifact,second_review,now)
    except (ValueError,TypeError,OverflowError,RecursionError):
        return NewsAssessment("unverified","calendar_qualification_failed")
    # The result is only a calendar observation for the fixed event catalog.
    return assess_news(now,first,second)
