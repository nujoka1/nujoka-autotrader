"""Strict M15 OHLCV ingestion and close-only research benchmark."""
from datetime import datetime, timezone
from decimal import Decimal
from .replay import Bar
from .backtest import compare

def validate_candles(rows, start_ms, end_ms):
    if type(start_ms) is not int or type(end_ms) is not int or start_ms >= end_ms:
        raise ValueError("invalid range")
    bars=[]
    previous=None
    for row in rows:
        t,o,h,l,c,v=(row[k] for k in ("timestamp","open","high","low","close","volume"))
        if any(type(x) is not int for x in (t,o,h,l,c,v)):
            raise ValueError("integer fields required")
        if not (start_ms <= t < end_ms and t % 900000 == 0 and 0 < l <= min(o,c) <= max(o,c) <= h and v >= 0):
            raise ValueError("invalid candle")
        if previous is not None and t-previous != 900000:
            raise ValueError("noncontiguous candle window")
        previous=t
        bars.append(Bar(datetime.fromtimestamp(t/1000,timezone.utc),Decimal(c)/100000))
    if not bars:
        raise ValueError("empty candle window")
    return tuple(bars)

def sensitivity(rows,start_ms,end_ms):
    bars=validate_candles(rows,start_ms,end_ms)
    return {cost:compare(bars,window=20,round_trip_cost=Decimal(cost)/100000) for cost in (0,10,20,30)}
