"""Fixed generated market/calendar tapes; no historical inputs or files."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from .calendar_qualification import COVERAGE, PROTOCOL, SourceReview, canonical
from .calendar_replay import CalendarTimeline, ReviewedVersion, EPOCH
from .market_conditions import TimedQuote
from .momentum_pullback import CompletedMid, MINUTE_MS
from .pullback_market_gate import PullbackMarketGate
from .pullback_research_protocol import SCENES, SCENARIOS, identity

MID = 220_001


def utc(ms):
    return EPOCH+timedelta(milliseconds=ms)


def stamp(ms):
    return utc(ms).isoformat(timespec="seconds").replace("+00:00","Z")


def calendar(form, mood):
    if mood=="missing":
        return CalendarTimeline((),())
    available=form-5*MINUTE_MS
    def version(source):
        events=[] if mood=="clear" else [{
            "event_id":"usd-cpi:synthetic","family":"usd-cpi","currency":"USD",
            "wall_time":utc(form).replace(tzinfo=None).isoformat(timespec="seconds"),
            "source_timezone":"UTC","scheduled_utc":stamp(form)}]
        payload=canonical({"protocol":PROTOCOL,"source_id":"fixture-"+source,
            "available_utc":stamp(available),"coverage_start_utc":stamp(form-2*60*MINUTE_MS),
            "coverage_end_utc":stamp(form+2*60*MINUTE_MS),"covered_families":list(COVERAGE),
            "events":events})
        def digest(label):
            return sha256(f"fixture:{source}:{available}:{label}".encode()).hexdigest()
        review=SourceReview("fixture-"+source,"publisher-"+source,"lineage-"+source,
            sha256(payload).hexdigest(),digest("original"),digest("availability"),
            digest("rights"),digest("review"),"fixture-reviewer",utc(available),True,True)
        return ReviewedVersion(payload,review)
    return CalendarTimeline((version("a"),),(version("b"),))


@dataclass(frozen=True)
class Tape:
    scene_id: str
    start_ms: int
    formation_ms: int
    events: tuple[CompletedMid | TimedQuote, ...]
    timeline: CalendarTimeline
    regime: str
    session: str
    gate_policy_sha256: str
    sha256: str


def generate(scene,scenario):
    if scene not in SCENES or scenario not in SCENARIOS:
        raise ValueError("only registered generated fixture scenes/scenarios")
    start=(datetime.fromisoformat(scene.day).replace(hour=scene.hour,tzinfo=timezone.utc)-EPOCH)//timedelta(milliseconds=1)
    form=start+31*MINUTE_MS
    confirmation=form+MINUTE_MS
    events=[]
    def reflect(price):
        return MID+scene.side*(price-MID)
    def bar(t,lo,hi,close=None,count=10):
        close=hi if close is None else close
        return CompletedMid(t,t+MINUTE_MS,1,reflect(lo),max(reflect(lo),reflect(hi)),
                            min(reflect(lo),reflect(hi)),reflect(close),count)
    def quote(t,mid):
        mid=reflect(mid)
        spread=(3 if mid%2 else 2)+scenario.extra_quote_spread_points
        bid=(mid-spread)//2
        return TimedQuote(t,t,t,bid,bid+spread)
    for i in range(81*15):
        half=45 if scene.high_volatility and i<61*15 else 100
        events.append(bar(start-(81*15-i)*MINUTE_MS,MID-half,MID+half,MID))
    bars=[bar(start+i*MINUTE_MS,MID-10,MID+10) for i in range(15)]
    for i in range(15):
        center=MID+20*i
        half=40 if i>=12 else 12
        bars.append(bar(start+(15+i)*MINUTE_MS,center-half,center+half))
    peak=MID+20*14+40
    formation=bar(start+30*MINUTE_MS,peak-70,peak-10)
    events.extend(bars)
    for i in range(22):
        events.append(quote(form-(21-i)*50,peak-10))
    events.append(formation)
    # Causal attribution from the same observations up to formation only.
    gate=PullbackMarketGate()
    for event in events:
        if type(event) is CompletedMid:
            gate.update_m1(event,asof_ms=event.available_ms)
        else:
            gate.update_quote(event)
    observed=gate.observe(form)
    trigger=peak-6
    for t in range(form+1000,confirmation,1000):
        events.append(quote(t,peak-10))
    events.append(quote(confirmation,trigger))
    events.append(bar(form,trigger-66 if scene.strong_confirmation else trigger-46,
                      trigger+14,trigger,12 if scene.strong_confirmation else 10))
    # Same timestamped price path for every strategy in the cell's scenario.
    # Quotes remain stable through both possible entry latencies.
    for dt in (100,200,300,400,500,600):
        # Deterministic price drift exposes adverse latency to a different
        # executable price, not merely a different timestamp.
        events.append(quote(confirmation+dt,trigger+(8 if dt>=400 else 0)))
    if scene.path=="momentum":
        # 13+ minutes of complete M1s, mild reversal after two fully
        # post-entry M5s. The fixed target/stop control stays open longer.
        for i in range(13):
            c=trigger+(20 if i<8 else 8)
            t=confirmation+i*MINUTE_MS
            for offset in range(1000,MINUTE_MS+1,1000):
                events.append(quote(t+offset,c))
            events.append(bar(t,c-4,c+4,c))
        finish=confirmation+13*MINUTE_MS
        for dt in (100,200,300,400,500,600,700,800):
            events.append(quote(finish+dt,trigger+8))
        finish+=800
        destination=trigger+445
    else:
        finish=confirmation+600
        destination=trigger-230 if scene.path=="stop" else trigger+445
    for dt in (100,200,300,400,500,600,700,800):
        drift=-12 if scene.path=="stop" and dt>=400 else 0
        events.append(quote(finish+dt,destination+drift))
    timeline=calendar(form,scene.news)
    # Complete immutable tape identity binds actual event bytes and calendar
    # receipt fields, not merely scene ID. Timestamps remain development-only.
    calendars=[]
    for stream in (timeline.first,timeline.second):
        calendars.append([{"artifact":v.artifact.decode("utf-8"),"review":{
            **asdict(v.review),"verified_available_utc":v.review.verified_available_utc.isoformat()}}
            for v in stream])
    digest=identity({"events":[{"kind":type(e).__name__,**asdict(e)} for e in events],
                     "calendar":calendars})
    return Tape(scene.day,start,form,tuple(events),timeline,observed.condition.volatility_band,
                observed.session.bucket,observed.policy_sha256,digest)
