"""AT-M009: bounded causal context for generated FX fixtures only.

Not a provider qualification, model fit, historical loader or trade authority.
The caller supplies closed, explicitly available synthetic observations; the
tracker verifies ordering and completeness, not authenticity of a real feed.
"""
from dataclasses import asdict, dataclass
from fractions import Fraction
from hashlib import sha256

from .calendar_qualification import canonical
from .momentum_pullback import START_MS, END_MS, MINUTE_MS

PROTOCOL = "fx_context_closed_m5_fixture_v1"
BAR_MS = 5*MINUTE_MS
MAX_PUBLICATION_DELAY_MS = 30_000
MIN_ALIGNED = 3


@dataclass(frozen=True)
class Instrument:
    symbol: str
    points_per_price: int
    eurusd_orientation: int


# +1: USD as quote currency. -1: USD as base currency. A directional
# hypothesis about common USD movement, not measured correlation or beta.
INSTRUMENTS = (
    Instrument("GBPUSD",100_000,1),
    Instrument("AUDUSD",100_000,1),
    Instrument("USDJPY",1_000,-1),
    Instrument("USDCHF",100_000,-1),
    Instrument("USDCAD",100_000,-1),
)


def policy_identity():
    return sha256(canonical({"protocol":PROTOCOL,
        "instruments":[asdict(i) for i in INSTRUMENTS],"bar_ms":BAR_MS,
        "max_publication_delay_ms":MAX_PUBLICATION_DELAY_MS,
        "minimum_aligned":MIN_ALIGNED,"require_all":True,
        "interval":"last two consecutive M5 closes; exact latest UTC bucket",
        "normalization":"orientation times (last-prev)/prev; sign-only vote",
        "flat_vote":"neutral","future_or_stale":"unverified",
        "revision":"reject; permanent input fault for this isolated fixture",
        "synthetic_only":True})).hexdigest()


POLICY_SHA256 = policy_identity()


def _time(value):
    return type(value) is int and START_MS<=value<END_MS


@dataclass(frozen=True)
class ContextBar:
    symbol: str
    close_ms: int
    available_ms: int
    close_x2: int
    points_per_price: int
    complete: bool
    source: str = "generated_fixture"

    def __post_init__(self):
        instrument=next((i for i in INSTRUMENTS if i.symbol==self.symbol),None)
        if (type(self.symbol) is not str or instrument is None
                or type(self.source) is not str or self.source!="generated_fixture"
                or not _time(self.close_ms) or not _time(self.available_ms)
                or self.close_ms-BAR_MS<START_MS or self.close_ms%BAR_MS
                or self.available_ms<self.close_ms
                or type(self.close_x2) is not int or not 0<self.close_x2<=10**12
                or type(self.points_per_price) is not int
                or self.points_per_price!=instrument.points_per_price
                or type(self.complete) is not bool):
            raise ValueError("invalid typed synthetic closed M5 context bar")

    @property
    def sha256(self):
        return sha256(canonical(asdict(self))).hexdigest()


@dataclass(frozen=True)
class SymbolEvidence:
    symbol: str
    previous_sha256: str | None
    latest_sha256: str | None
    previous_close_ms: int | None
    latest_close_ms: int | None
    previous_available_ms: int | None
    latest_available_ms: int | None
    normalized_return: str | None
    vote: int | None
    reason: str | None


@dataclass(frozen=True)
class ContextAssessment:
    asof_ms: int
    side: int
    expected_close_ms: int
    status: str
    reason: str
    aligned: int
    opposite: int
    neutral: int
    evidence: tuple[SymbolEvidence, ...]
    policy_sha256: str = POLICY_SHA256

    @property
    def trading_authorized(self):
        return False


class ContextTracker:
    """Single monotonic availability clock; at most two bars per symbol.

    All input faults latch. Gaps/stale/incomplete buckets cannot be silently
    filled, but a later contiguous healthy pair may restore data readiness
    in a new decision. A rejected execution case itself never revives.
    """
    def __init__(self):
        self._clock=None
        self._fault=None
        self._bars={i.symbol:() for i in INSTRUMENTS}

    @property
    def fault(self):
        return self._fault

    def _fail(self,reason):
        if self._fault is None:
            self._fault=reason
        return False

    def advance(self,now):
        if not _time(now):
            return self._fail("invalid_or_restricted_clock")
        if self._clock is not None and now<self._clock:
            return self._fail("availability_regression")
        self._clock=now
        return self._fault is None

    def ingest(self,bar):
        if type(bar) is not ContextBar:
            return self._fail("invalid_context_record")
        try:
            bar.__post_init__()
        except (ValueError,TypeError,AttributeError):
            return self._fail("invalid_context_record")
        if not self.advance(bar.available_ms):
            return False
        previous=self._bars[bar.symbol]
        if previous and bar.close_ms<=previous[-1].close_ms:
            return self._fail("duplicate_revised_or_reversed_bucket")
        self._bars[bar.symbol]=(previous+(bar,))[-2:]
        return True

    def assess(self,now,side):
        if not _time(now) or type(side) is not int or side not in (-1,1):
            self._fail("invalid_decision")
            raise ValueError("typed development context decision required")
        self.advance(now)
        expected=now//BAR_MS*BAR_MS
        if self._fault:
            return ContextAssessment(now,side,expected,"unverified",self._fault,0,0,0,())
        evidence=[]
        for instrument in INSTRUMENTS:
            rows=self._bars[instrument.symbol]
            latest=rows[-1] if rows else None
            prev=rows[-2] if len(rows)==2 else None
            failure=None
            value=None
            vote=None
            if latest is None:
                failure="missing_symbol"
            elif latest.close_ms!=expected:
                failure="stale_or_unsynchronized_bucket"
            elif prev is None:
                failure="missing_previous_bucket"
            elif prev.close_ms!=expected-BAR_MS:
                failure="noncontiguous_buckets"
            elif not latest.complete or not prev.complete:
                failure="incomplete_bucket"
            elif (latest.available_ms>now or prev.available_ms>now):
                failure="future_availability"
            elif any(b.available_ms-b.close_ms>MAX_PUBLICATION_DELAY_MS for b in rows):
                failure="late_publication"
            else:
                move=instrument.eurusd_orientation*Fraction(latest.close_x2-prev.close_x2,prev.close_x2)
                value=f"{move.numerator}/{move.denominator}"
                vote=(move>0)-(move<0)
            evidence.append(SymbolEvidence(instrument.symbol,
                prev.sha256 if prev else None,latest.sha256 if latest else None,
                prev.close_ms if prev else None,latest.close_ms if latest else None,
                prev.available_ms if prev else None,latest.available_ms if latest else None,
                value,vote,failure))
        if any(e.reason for e in evidence):
            # No partial vote tally can pass the coverage gate.
            return ContextAssessment(now,side,expected,"unverified","incomplete_context",0,0,0,
                                     tuple(evidence))
        aligned=sum(e.vote==side for e in evidence)
        opposite=sum(e.vote==-side for e in evidence)
        neutral=sum(e.vote==0 for e in evidence)
        allowed=aligned>=MIN_ALIGNED
        return ContextAssessment(now,side,expected,"aligned" if allowed else "not_aligned",
            "majority_aligned" if allowed else "insufficient_alignment",
            aligned,opposite,neutral,tuple(evidence))
