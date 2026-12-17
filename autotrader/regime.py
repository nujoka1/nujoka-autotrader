"""Causal, deterministic M15 regime baseline. Not a trained classifier."""
from collections import deque

PERIOD=900000

class RegimeClassifier:
    """20 short and 60 reference true ranges; integer ratio comparisons."""
    def __init__(self):
        self.ranges=deque(maxlen=60)
        self.closes=deque(maxlen=21)
        self.previous=None
    def update(self,t,o,h,l,c,n):
        if any(type(v) is not int for v in (t,o,h,l,c,n)) or t%PERIOD or not 0<l<=min(o,c)<=max(o,c)<=h or n<=0:
            raise ValueError("invalid bar")
        if self.previous is not None:
            if t<=self.previous:
                raise ValueError("nonincreasing regime input")
            if t!=self.previous+PERIOD:
                self.ranges.clear()
                self.closes.clear()
        self.previous=t
        prior=self.closes[-1] if self.closes else None
        if prior is not None:
            self.ranges.append(max(h-l,abs(h-prior),abs(l-prior)))
        self.closes.append(c)
        if len(self.ranges)<60:
            return "unknown"
        short=sum(list(self.ranges)[-20:])
        reference=sum(self.ranges)
        if reference==0:
            return "range"
        # Recent average TR > 1.5 times full reference average.
        if 2*3*short>3*reference:
            return "high_volatility"
        path=sum(abs(b-a) for a,b in zip(self.closes,list(self.closes)[1:]))
        displacement=self.closes[-1]-self.closes[0]
        # Efficiency >= 0.5 and displacement >= 2 recent average TR.
        if path and 2*abs(displacement)>=path and 10*abs(displacement)>=short:
            return "bull" if displacement>0 else "bear"
        return "range"
