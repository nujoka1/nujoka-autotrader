"""Deterministic offline clock labels, not an exchange or broker calendar.

Session windows and rollover buffers are proposed research conventions, not
measured liquidity or tradability. No historical data loader or live access.
"""
from dataclasses import dataclass,asdict
from datetime import datetime,time,timedelta,timezone
from hashlib import sha256
from importlib.resources import files
from io import BytesIO
import json
from pathlib import Path
from types import MappingProxyType
import zoneinfo

from .development_boundary import development_range
from .research_admission import DEVELOPMENT_START,DEVELOPMENT_END
from .tick_execution import Intent,Trade

PROTOCOL="session_clock_fixture_v1"
EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)
WEEKEND_BOUNDARY_MINUTE=17*60
TRANSITION_BUFFER_MINUTES=15
WEEKDAYS=(0,1,2,3,4)
WEEK_CLOSE_DAY=4
WEEK_OPEN_DAY=6
DAILY_ROLLOVER_DAYS=(0,1,2,3)
REFERENCE_ZONE="America/New_York"


@dataclass(frozen=True)
class Window:
    name: str
    zone: str
    start_minute: int
    end_minute: int


# Explicit candidate research windows, half-open in local weekday time.
WINDOWS=(
    Window("sydney","Australia/Sydney",8*60,17*60),
    Window("tokyo","Asia/Tokyo",9*60,18*60),
    Window("london","Europe/London",8*60,17*60),
    Window("new_york","America/New_York",8*60,17*60),
)
ZONE_KEYS=frozenset(w.zone for w in WINDOWS)


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")


def _load_rules(key):
    """Load and hash the exact IANA timezone rules used for classification."""
    if key not in ZONE_KEYS:
        raise ValueError("unknown session timezone")
    parts=key.split("/")
    for root in zoneinfo.TZPATH:
        try:
            data=Path(root).joinpath(*parts).read_bytes()
        except FileNotFoundError:
            continue
        break
    else:
        try:
            data=files("tzdata.zoneinfo").joinpath(*parts).read_bytes()
        except (ModuleNotFoundError,FileNotFoundError) as exc:
            raise ValueError("required timezone rules unavailable") from exc
    # Use these exact bytes, not an independently cached ZoneInfo instance.
    return zoneinfo.ZoneInfo.from_file(BytesIO(data),key=key),sha256(data).hexdigest()


def _minute(local):
    return local.hour*60+local.minute


def _utc_development(stamp):
    if (type(stamp) is not datetime or stamp.tzinfo is not timezone.utc
            or not DEVELOPMENT_START<=stamp<DEVELOPMENT_END):
        raise ValueError("explicit UTC development timestamp required")
    return stamp


@dataclass(frozen=True)
class SessionLabel:
    utc: datetime
    clock_sessions: tuple[str,...]
    bucket: str
    weekend_proxy: bool
    weekly_transition_proxy: bool
    daily_rollover_proxy: bool
    local_times: tuple[tuple[str,str],...]
    policy_sha256: str

    @property
    def trading_authorized(self):
        return False


@dataclass(frozen=True,init=False)
class SessionClock:
    """Frozen research policy with exact timezone-rule fingerprints."""
    _zones: MappingProxyType
    rule_sha256: MappingProxyType
    policy_sha256: str
    def __init__(self):
        zones={}
        digests={}
        for key in sorted(ZONE_KEYS):
            zones[key],digests[key]=_load_rules(key)
        object.__setattr__(self,"_zones",MappingProxyType(zones))
        object.__setattr__(self,"rule_sha256",MappingProxyType(digests))
        object.__setattr__(self,"policy_sha256",sha256(_canonical({
            "protocol":PROTOCOL,"windows":[asdict(w) for w in WINDOWS],
            "timezone_rules_sha256":digests,"weekend_boundary_minute":WEEKEND_BOUNDARY_MINUTE,
            "transition_buffer_minutes":TRANSITION_BUFFER_MINUTES,
            "reference_zone":REFERENCE_ZONE,"weekdays":WEEKDAYS,
            "week_close_day":WEEK_CLOSE_DAY,"week_open_day":WEEK_OPEN_DAY,
            "daily_rollover_days":DAILY_ROLLOVER_DAYS,
            "window_end_exclusive":True,
            "bucket_priority":["weekend_proxy","weekly_transition_proxy","daily_rollover_proxy","clock_sessions"],
        })).hexdigest())

    def classify(self,stamp):
        """Classify only the timestamp supplied, independent of price history."""
        stamp=_utc_development(stamp)
        memberships=[]
        local_times=[]
        for window in WINDOWS:
            local=stamp.astimezone(self._zones[window.zone])
            local_times.append((window.name,local.isoformat()))
            if local.weekday() in WEEKDAYS and window.start_minute<=_minute(local)<window.end_minute:
                memberships.append(window.name)
        ny=stamp.astimezone(self._zones[REFERENCE_ZONE])
        day,minute=ny.weekday(),_minute(ny)
        near_boundary=(WEEKEND_BOUNDARY_MINUTE-TRANSITION_BUFFER_MINUTES
                       <=minute<WEEKEND_BOUNDARY_MINUTE+TRANSITION_BUFFER_MINUTES)
        weekend=(WEEK_CLOSE_DAY<day<WEEK_OPEN_DAY
                 or (day==WEEK_CLOSE_DAY and minute>=WEEKEND_BOUNDARY_MINUTE)
                 or (day==WEEK_OPEN_DAY and minute<WEEKEND_BOUNDARY_MINUTE))
        weekly=(day in (WEEK_CLOSE_DAY,WEEK_OPEN_DAY) and near_boundary)
        rollover=(day in DAILY_ROLLOVER_DAYS and near_boundary)
        # Raw memberships are retained even around the weekly-close proxy.
        # Exactly one bucket per observation; overlaps are their own buckets.
        if weekend:
            bucket="weekend_proxy"
        elif weekly:
            bucket="weekly_transition_proxy"
        elif rollover:
            bucket="daily_rollover_proxy"
        elif memberships:
            bucket="+".join(memberships)
        else:
            bucket="off_session_proxy"
        return SessionLabel(stamp,tuple(memberships),bucket,weekend,weekly,rollover,
                            tuple(local_times),self.policy_sha256)

    def classify_ms(self,ms):
        if type(ms) is not int or ms<0:
            raise ValueError("integer UTC milliseconds required")
        try:
            stamp=EPOCH+timedelta(milliseconds=ms)
        except OverflowError as exc:
            raise ValueError("invalid timestamp") from exc
        return self.classify(stamp)


def attribute_fixture(intents,trades,*,start,end,clock):
    """Synthetic research attribution with non-overlapping entry-time buckets.

    Counts intents at availability and closed trades at actual fill; these
    are different cohorts, not a conversion rate or proof of an edge.
    An overlap is counted once. The caller must supply a single candidate's
    chronologically ordered intents and closed trades.
    """
    development_range(start,end)
    if type(clock) is not SessionClock:
        raise ValueError("explicit session clock required")
    lo=(datetime.combine(start,time.min,timezone.utc)-EPOCH)//timedelta(milliseconds=1)
    hi=(datetime.combine(end,time.min,timezone.utc)-EPOCH)//timedelta(milliseconds=1)
    buckets={}
    def bucket(ms):
        key=clock.classify_ms(ms).bucket
        return buckets.setdefault(key,{"signals":0,"closed_trades":0,"winning_trades":0,
                                        "losing_trades":0,"flat_trades":0,"net_points":0})
    previous=None
    for intent in intents:
        if (type(intent) is not Intent or not lo<=intent.ms<hi
                or previous is not None and intent.ms<=previous):
            raise ValueError("invalid or nonincreasing fixture intent")
        previous=intent.ms
        bucket(intent.ms)["signals"]+=1
    previous_exit=None
    for trade in trades:
        if (type(trade) is not Trade
                or any(type(v) is not int for v in (
                    trade.entry_ms,trade.exit_ms,trade.side,trade.entry,trade.exit,
                    trade.gross_points,trade.net_points))
                or not lo<=trade.entry_ms<trade.exit_ms<hi
                or previous_exit is not None and trade.entry_ms<previous_exit
                or trade.side not in (-1,1) or min(trade.entry,trade.exit)<=0
                or trade.reason not in ("stop","target")
                or trade.gross_points!=trade.side*(trade.exit-trade.entry)
                or trade.net_points>trade.gross_points):
            raise ValueError("invalid or overlapping closed fixture trade")
        previous_exit=trade.exit_ms
        row=bucket(trade.entry_ms)
        row["closed_trades"]+=1
        row["winning_trades"]+=int(trade.net_points>0)
        row["losing_trades"]+=int(trade.net_points<0)
        row["flat_trades"]+=int(trade.net_points==0)
        row["net_points"]+=trade.net_points
    totals={key:sum(row[key] for row in buckets.values()) for key in (
        "signals","closed_trades","winning_trades","losing_trades","flat_trades","net_points")}
    # Exact expectancy ratio for observed closed trades; absent sample stays
    # undefined. No annualized or capital-adjusted performance implied.
    for row in [*buckets.values(),totals]:
        row["mean_net_points_ratio"]=({"numerator":row["net_points"],"denominator":row["closed_trades"]}
                                      if row["closed_trades"] else None)
    return {"protocol":PROTOCOL,"policy_sha256":clock.policy_sha256,
            "timezone_rules_sha256":dict(clock.rule_sha256),
            "start":start.isoformat(),"end_exclusive":end.isoformat(),
            "buckets":dict(sorted(buckets.items())),"totals":totals,
            "synthetic_only":True,"research_accepted":False,"trading_authorized":False}
