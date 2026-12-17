"""Offline validation of decoded read-only historical tick responses."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Tick:
    timestamp_ms: int
    price: int

def decode_ticks(records, *, start_ms, end_ms, has_more):
    """Decode newest-first timestamps; reject incomplete or ambiguous pages."""
    if type(start_ms) is not int or type(end_ms) is not int or not 0 <= start_ms <= end_ms or end_ms-start_ms > 604800000:
        raise ValueError("invalid history range")
    if has_more is not False:
        raise ValueError("truncated or unknown completeness")
    result=[]
    stamp=None
    for row in records:
        delta,price=row.timestamp,row.tick
        if type(delta) is not int or type(price) is not int or price <= 0 or delta < 0:
            raise ValueError("invalid tick")
        stamp=delta if stamp is None else stamp-delta
        if not start_ms <= stamp <= end_ms:
            raise ValueError("tick outside requested range")
        result.append(Tick(stamp,price))
    return tuple(reversed(result))
