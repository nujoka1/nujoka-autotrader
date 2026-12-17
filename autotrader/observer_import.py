"""Offline import of explicitly dated NujokaDemoObserver log samples."""
import re
from datetime import date, datetime, timezone
from decimal import Decimal as D
from .paper import Quote

PATTERN = re.compile(r"EUR/USD\s+Bid ([0-9]+\.[0-9]{5})\s+Ask ([0-9]+\.[0-9]{5})\s+Spread ([0-9]+\.[0-9]) pips\s+(\d{2}:\d{2}:\d{2}) UTC\s+\| Demo observation only")

def parse_sample(line, utc_date):
    if type(utc_date) is not date:
        raise ValueError("explicit verified UTC calendar date required")
    match = PATTERN.fullmatch(line.strip())
    if not match:
        raise ValueError("unrecognized observer sample")
    bid, ask, spread, clock = match.groups()
    stamp = datetime.fromisoformat(f"{utc_date.isoformat()}T{clock}+00:00")
    q = Quote(stamp.astimezone(timezone.utc),D(bid),D(ask))
    if abs((q.ask-q.bid)*10000-D(spread)) > D("0.05"):
        raise ValueError("spread mismatch")
    return q

def import_samples(lines, utc_date):
    """One explicitly dated session only; gaps retained, never interpolated."""
    previous=None
    for line in lines:
        quote=parse_sample(line,utc_date)
        if previous is not None and quote.time <= previous:
            raise ValueError("duplicate, reversal or midnight rollover")
        previous=quote.time
        yield quote
