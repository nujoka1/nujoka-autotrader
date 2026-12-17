"""Streaming UTC OHLC aggregation from validated chronological quotes."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

PERIODS=(1,5,15,30,60,240,1440)
EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)

@dataclass(frozen=True)
class Candle:
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    ticks: int

def aggregate(quotes,minutes=15,side="bid"):
    if type(minutes) is not int or minutes not in PERIODS or side not in ("bid","ask","mid"):
        raise ValueError("unsupported period or quote side")
    from datetime import timedelta
    current=None
    previous=None
    for q in quotes:
        if q.time.tzinfo is None or q.time.utcoffset() is None:
            raise ValueError("timezone required")
        stamp=q.time.astimezone(timezone.utc)
        if previous is not None and stamp<previous:
            raise ValueError("out of order tick")
        previous=stamp
        if not q.bid.is_finite() or not q.ask.is_finite() or not 0<q.bid<=q.ask:
            raise ValueError("invalid quote")
        elapsed=stamp-EPOCH
        bucket=EPOCH+timedelta(minutes=((elapsed.days*1440+elapsed.seconds//60)//minutes)*minutes)
        p=q.bid if side=="bid" else q.ask if side=="ask" else (q.bid+q.ask)/2
        if current is None or current.timestamp!=bucket:
            if current is not None:
                yield current
            current=Candle(bucket,p,p,p,p,1)
        else:
            current=Candle(bucket,current.open,max(current.high,p),min(current.low,p),p,current.ticks+1)
    if current is not None:
        yield current
