"""Causal offline volatility and quote-quality diagnostics for EUR/USD.

No data loader, order authority, depth estimate, fitted thresholds or runtime
integration. Inputs are explicit completed-bar and as-of quote fixtures.
"""
from collections import deque
from dataclasses import asdict,dataclass
from datetime import datetime,timezone,timedelta
from hashlib import sha256
import json

from .research_admission import DEVELOPMENT_START,DEVELOPMENT_END

EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)
START_MS=(DEVELOPMENT_START-EPOCH)//timedelta(milliseconds=1)
END_MS=(DEVELOPMENT_END-EPOCH)//timedelta(milliseconds=1)
PROTOCOL="market_condition_fixture_v2"


@dataclass(frozen=True)
class ConditionPolicy:
    period_ms:int=900000
    recent_bars:int=20
    reference_bars:int=60
    spread_reference_samples:int=21
    max_quote_age_ms:int=2000
    max_receipt_gap_ms:int=5000
    max_bar_age_ms:int=900000
    wide_spread_points:int=30
    low_ratio_num:int=3
    low_ratio_den:int=4
    high_ratio_num:int=3
    high_ratio_den:int=2
    extreme_ratio_num:int=3
    extreme_ratio_den:int=1
    spread_expansion_ratio:int=2
    jump_reference_atr_ratio:int=1


# Frozen research hypotheses; no runtime tuning or calibrated claims.
POLICY=ConditionPolicy()
POLICY_SHA256=sha256(json.dumps({"protocol":PROTOCOL,"policy":asdict(POLICY),
                               "quote_scale":100000,"bar_scale":200000},
                              sort_keys=True,separators=(",",":")).encode()).hexdigest()


def _dev_ms(stamp):
    if type(stamp) is not int or not START_MS<=stamp<END_MS:
        raise ValueError("development UTC milliseconds required")
    return stamp


@dataclass(frozen=True)
class ClosedMidBar:
    open_ms:int
    available_ms:int
    open_x2:int
    high_x2:int
    low_x2:int
    close_x2:int
    tick_count:int

    def __post_init__(self):
        _dev_ms(self.open_ms)
        _dev_ms(self.available_ms)
        if (self.open_ms%POLICY.period_ms or self.available_ms<self.open_ms+POLICY.period_ms
                or any(type(v) is not int for v in (self.open_x2,self.high_x2,
                                                    self.low_x2,self.close_x2,self.tick_count))
                or not 0<self.low_x2<=min(self.open_x2,self.close_x2)
                or not max(self.open_x2,self.close_x2)<=self.high_x2
                or self.tick_count<=0):
            raise ValueError("invalid completed doubled-point mid bar")


@dataclass(frozen=True)
class TimedQuote:
    available_ms:int
    bid_ms:int
    ask_ms:int
    bid_points:int
    ask_points:int

    def __post_init__(self):
        for stamp in (self.available_ms,self.bid_ms,self.ask_ms):
            _dev_ms(stamp)
        if (max(self.bid_ms,self.ask_ms)>self.available_ms
                or any(type(v) is not int for v in (self.bid_points,self.ask_points))
                or not 0<self.bid_points<=self.ask_points):
            raise ValueError("invalid or future-side quote")


@dataclass(frozen=True)
class Ratio:
    """Integer numerator/denominator, no rounding of prices or thresholds."""
    numerator:int
    denominator:int


@dataclass(frozen=True)
class ConditionObservation:
    asof_ms:int
    policy_sha256:str
    status:str
    volatility_band:str
    volatility_ratio:Ratio|None
    recent_atr_points:Ratio|None
    reference_atr_points:Ratio|None
    recent_atr_bps:Ratio|None
    completed_true_ranges:int
    bar_age_ms:int|None
    bar_availability_delay_ms:int|None
    quote_age_ms:int|None
    receipt_age_ms:int|None
    spread_points:int|None
    prior_spread_median_points:int|None
    prior_spread_samples:int
    spread_ratio:Ratio|None
    inter_receipt_gap_ms:int|None
    midpoint_jump_x2:int|None
    jump_reference_atr_ratio:Ratio|None
    data_issues:tuple[str,...]
    stress_flags:tuple[str,...]
    quote:TimedQuote|None=None

    @property
    def trading_authorized(self):
        return False


class MarketConditions:
    """Bounded-state tracker with one nondecreasing availability clock."""
    def __init__(self):
        self._clock=None
        self._bar=None
        self._ranges=deque(maxlen=POLICY.recent_bars+POLICY.reference_bars)
        self._quote=None
        self._spreads=deque(maxlen=POLICY.spread_reference_samples)
        self._prior_median=None
        self._prior_count=0
        self._receipt_gap=None
        self._jump_x2=None

    def _check_clock(self,now):
        _dev_ms(now)
        if self._clock is not None and now<self._clock:
            raise ValueError("noncausal observation order")

    def update_bar(self,bar):
        if type(bar) is not ClosedMidBar:
            raise ValueError("typed completed bar required")
        self._check_clock(bar.available_ms)
        prior=self._bar
        if prior is not None and bar.open_ms<=prior.open_ms:
            raise ValueError("duplicate or reversed bar")
        if prior is not None and bar.open_ms==prior.open_ms+POLICY.period_ms:
            self._ranges.append(max(bar.high_x2-bar.low_x2,
                                    abs(bar.high_x2-prior.close_x2),abs(bar.low_x2-prior.close_x2)))
        else:
            # Never bridge a missing bar or weekend gap into the ATR estimate.
            self._ranges.clear()
        self._bar=bar
        self._clock=bar.available_ms

    def update_quote(self,quote):
        if type(quote) is not TimedQuote:
            raise ValueError("typed quote with explicit availability and side clocks required")
        self._check_clock(quote.available_ms)
        prior=self._quote
        if prior is not None and quote.available_ms<=prior.available_ms:
            raise ValueError("ambiguous or reversed quote availability")
        if prior is not None and (quote.bid_ms<prior.bid_ms or quote.ask_ms<prior.ask_ms):
            raise ValueError("reversed quote-side event time")
        if prior is not None and ((quote.bid_ms==prior.bid_ms and quote.bid_points!=prior.bid_points)
                                  or (quote.ask_ms==prior.ask_ms and quote.ask_points!=prior.ask_points)):
            raise ValueError("price changed without new side timestamp")
        if prior is not None and quote.bid_ms==prior.bid_ms and quote.ask_ms==prior.ask_ms:
            raise ValueError("no new quote-side event")
        fresh=quote.available_ms-min(quote.bid_ms,quote.ask_ms)<=POLICY.max_quote_age_ms
        prior_fresh=(prior is not None and
                     quote.available_ms-min(prior.bid_ms,prior.ask_ms)<=POLICY.max_quote_age_ms)
        gap=quote.available_ms-prior.available_ms if prior is not None else None
        discontinuity=gap is not None and gap>POLICY.max_receipt_gap_ms
        if not fresh or not prior_fresh or discontinuity:
            self._spreads.clear()
        self._prior_count=len(self._spreads)
        self._prior_median=(
            sorted(self._spreads)[POLICY.spread_reference_samples//2]
            if self._prior_count==POLICY.spread_reference_samples else None
        )
        self._jump_x2=(abs(quote.bid_points+quote.ask_points-prior.bid_points-prior.ask_points)
                       if fresh and prior_fresh and not discontinuity else None)
        if fresh:
            self._spreads.append(quote.ask_points-quote.bid_points)
        self._quote=quote
        self._receipt_gap=gap
        self._clock=quote.available_ms

    def observe(self,now_ms):
        self._check_clock(now_ms)
        issues=[]
        stress=[]
        band="unknown"
        vol_ratio=recent_atr=reference_atr=recent_bps=None
        bar_age=bar_delay=None
        recent_sum=reference_sum=None
        if self._bar is None:
            issues.append("missing_completed_bar")
        else:
            closed=self._bar.open_ms+POLICY.period_ms
            bar_age=now_ms-closed
            bar_delay=self._bar.available_ms-closed
            if bar_age>POLICY.max_bar_age_ms:
                issues.append("stale_completed_bar")
            if len(self._ranges)<POLICY.recent_bars+POLICY.reference_bars:
                issues.append("volatility_warmup")
            elif bar_age<=POLICY.max_bar_age_ms:
                values=tuple(self._ranges)
                reference_sum=sum(values[:POLICY.reference_bars])
                recent_sum=sum(values[POLICY.reference_bars:])
                recent_atr=Ratio(recent_sum,2*POLICY.recent_bars)
                reference_atr=Ratio(reference_sum,2*POLICY.reference_bars)
                recent_bps=Ratio(recent_sum*10000,POLICY.recent_bars*self._bar.close_x2)
                if reference_sum==0:
                    issues.append("zero_volatility_reference")
                else:
                    n=recent_sum*POLICY.reference_bars
                    d=reference_sum*POLICY.recent_bars
                    vol_ratio=Ratio(n,d)
                    if n*POLICY.extreme_ratio_den>=d*POLICY.extreme_ratio_num:
                        band="extreme"
                        stress.append("extreme_volatility")
                    elif n*POLICY.high_ratio_den>=d*POLICY.high_ratio_num:
                        band="high"
                    elif n*POLICY.low_ratio_den<=d*POLICY.low_ratio_num:
                        band="low"
                    else:
                        band="normal"
        quote_age=receipt_age=spread=spread_ratio=jump_ratio=None
        if self._quote is None:
            issues.append("missing_quote")
        else:
            q=self._quote
            quote_age=now_ms-min(q.bid_ms,q.ask_ms)
            receipt_age=now_ms-q.available_ms
            spread=q.ask_points-q.bid_points
            if quote_age>POLICY.max_quote_age_ms:
                issues.append("stale_quote_side")
            if receipt_age>POLICY.max_quote_age_ms:
                issues.append("stale_quote_receipt")
            if self._receipt_gap is not None and self._receipt_gap>POLICY.max_receipt_gap_ms:
                stress.append("receipt_gap")
            if self._prior_median is None:
                issues.append("spread_reference_warmup")
            elif self._prior_median==0:
                issues.append("zero_spread_reference")
            else:
                spread_ratio=Ratio(spread,self._prior_median)
                if (quote_age<=POLICY.max_quote_age_ms and receipt_age<=POLICY.max_quote_age_ms
                        and spread>=POLICY.spread_expansion_ratio*self._prior_median):
                    stress.append("spread_expansion")
            if (quote_age<=POLICY.max_quote_age_ms and receipt_age<=POLICY.max_quote_age_ms
                    and spread>POLICY.wide_spread_points):
                stress.append("wide_spread")
            if (self._jump_x2 is not None and reference_sum is not None and reference_sum>0
                    and quote_age<=POLICY.max_quote_age_ms and receipt_age<=POLICY.max_quote_age_ms):
                jump_ratio=Ratio(self._jump_x2*POLICY.reference_bars,reference_sum)
                if jump_ratio.numerator>=jump_ratio.denominator*POLICY.jump_reference_atr_ratio:
                    stress.append("large_midpoint_jump")
        status="unverified" if issues else ("stress_proxy" if stress else "observations_ready")
        self._clock=now_ms
        return ConditionObservation(now_ms,POLICY_SHA256,status,band,vol_ratio,recent_atr,
                    reference_atr,recent_bps,len(self._ranges),bar_age,bar_delay,
                    quote_age,receipt_age,spread,self._prior_median,self._prior_count,
                    spread_ratio,self._receipt_gap,self._jump_x2,jump_ratio,tuple(issues),tuple(stress),self._quote)
