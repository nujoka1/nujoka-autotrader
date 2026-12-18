"""Synthetic-only offline macro entry gating using reviewed as-of schedules.

No filesystem loaders, broker API, trading authorization, parameter tuning,
or authenticated provider access. The caller is responsible for trusted
custodian review records; the timeline is not a trusted receipt store.
"""
from bisect import bisect_right
from dataclasses import dataclass,asdict
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import re

from .calendar_qualification import (
    COVERAGE,PROTOCOL,SourceReview,assess_reviewed_news,canonical,
)
from .research_admission import (
    DEVELOPMENT_START,DEVELOPMENT_END,NEWS_WINDOW,MAX_CALENDAR_AGE,
)
from .development_boundary import development_range
from .tick_execution import Costs,Intent,Tick,EntryObservation,replay_many

EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)
REPLAY_PROTOCOL="calendar_gated_fixture_v1"
MAX_VERSIONS=100000


@dataclass(frozen=True)
class ReviewedVersion:
    artifact: bytes
    review: SourceReview


def _index(versions):
    """Index availability metadata only; never parse the future payloads."""
    if type(versions) is not tuple or len(versions)>MAX_VERSIONS:
        raise ValueError("invalid immutable calendar versions")
    stamps=[]
    identity=None
    for version in versions:
        if type(version) is not ReviewedVersion or type(version.review) is not SourceReview:
            raise ValueError("reviewed calendar version required")
        review=version.review
        source=(review.source_id,review.publisher_id,review.lineage_id)
        if (any(type(x) is not str or not re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}",x)
                for x in source) or (identity is not None and identity!=source)):
            raise ValueError("calendar source stream identity changed")
        identity=source
        stamp=review.verified_available_utc
        if (type(stamp) is not datetime or stamp.tzinfo is not timezone.utc
                or not DEVELOPMENT_START<=stamp<DEVELOPMENT_END
                or stamp.microsecond or (stamps and stamp<=stamps[-1])):
            raise ValueError("nonincreasing, subsecond or restricted calendar availability")
        stamps.append(stamp)
    return tuple(stamps)


@dataclass(frozen=True)
class CalendarTimeline:
    first: tuple[ReviewedVersion, ...]
    second: tuple[ReviewedVersion, ...]

    def __post_init__(self):
        object.__setattr__(self,"_first_index",_index(self.first))
        object.__setattr__(self,"_second_index",_index(self.second))

    def assess(self,ms):
        if type(ms) is not int or ms<0:
            return EntryObservation("unverified","invalid_decision_clock")
        try:
            now=EPOCH+timedelta(milliseconds=ms)
        except OverflowError:
            return EntryObservation("unverified","invalid_decision_clock")
        if not DEVELOPMENT_START<=now<DEVELOPMENT_END:
            return EntryObservation("unverified","outside_development")
        # No lookahead: choose the latest review availability at or before
        # the simulated clock, with no fallback after a bad newer snapshot.
        a,b=(bisect_right(index,now)-1 for index in (self._first_index,self._second_index))
        versions=tuple(v for v in (
            self.first[a] if a>=0 else None,self.second[b] if b>=0 else None) if v is not None)
        hashes=tuple(v.review.normalized_sha256 for v in versions
                     if type(v.review.normalized_sha256) is str
                     and re.fullmatch(r"[0-9a-f]{64}",v.review.normalized_sha256))
        if a<0 or b<0:
            return EntryObservation("unverified","missing_asof_review",hashes)
        first,second=self.first[a],self.second[b]
        result=assess_reviewed_news(now,first.artifact,first.review,second.artifact,second.review)
        return EntryObservation(result.status,result.reason,hashes,result.event_ids)


def policy_identity():
    """Bind the exact proposed policy, not evidence of efficacy or promotion."""
    return sha256(canonical({"replay_protocol":REPLAY_PROTOCOL,"calendar_protocol":PROTOCOL,
                             "coverage":list(COVERAGE),
                             "news_window_seconds":int(NEWS_WINDOW.total_seconds()),
                             "max_calendar_age_seconds":int(MAX_CALENDAR_AGE.total_seconds())})).hexdigest()


def replay_fixture(ticks,intents,timeline,*,start,end,costs=Costs()):
    """Run only in-memory synthetic streams over explicit development months.

    No data loader or CLI is provided. A result is a fixture diagnostic,
    never qualified research evidence. Legitimate historical use requires
    a reviewed warehouse integration and trusted receipt selection first.
    """
    development_range(start,end)
    if type(timeline) is not CalendarTimeline or type(costs) is not Costs:
        raise ValueError("explicit calendar timeline and validated costs required")
    lo=(datetime.combine(start,datetime.min.time(),timezone.utc)-EPOCH)//timedelta(milliseconds=1)
    hi=(datetime.combine(end,datetime.min.time(),timezone.utc)-EPOCH)//timedelta(milliseconds=1)
    def bounded(values,kind):
        for value in values:
            if type(value) is not kind or not lo<=value.ms<hi:
                raise ValueError("fixture outside declared development window")
            yield value
    result=replay_many(bounded(ticks,Tick),{"calendar":(bounded(intents,Intent),costs)},
                       entry_checks={"calendar":timeline.assess})["calendar"]
    return {"protocol":REPLAY_PROTOCOL,"policy_sha256":policy_identity(),
            "start":start.isoformat(),"end_exclusive":end.isoformat(),
            "synthetic_only":True,"costs":asdict(costs),"research_accepted":False,"trading_authorized":False,
            "result":result}
