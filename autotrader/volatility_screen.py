"""Offline exploratory candle screen, not executable fills."""
from dataclasses import dataclass
from .candle_backtest import validate_candles

@dataclass(frozen=True)
class Screen:
    strategy: str
    cost_points: int
    round_trips: int
    gross_points: int
    net_points: int
    drawdown_points: int

def screen(rows,start_ms,end_ms):
    rows=tuple(rows)
    validate_candles(rows,start_ms,end_ms)
    results=[]
    def sign(x):
        return (x>0)-(x<0)
    for strategy in ("trend","breakout","reversion"):
        for cost in (0,10,20,30):
            pos=gross=turns=net=peak=dd=0
            for i in range(21,len(rows)-2):
                h=rows[i-20:i]
                tr=sum(max(b["high"]-b["low"],abs(b["high"]-rows[i-21+j]["close"]),abs(b["low"]-rows[i-21+j]["close"])) for j,b in enumerate(h))
                delta=rows[i]["close"]*20-sum(b["close"] for b in h)
                slope=sum(b["close"] for b in h[10:])-sum(b["close"] for b in h[:10])
                if strategy=="trend":
                    target=sign(delta) if tr>0 and abs(delta)>tr and sign(delta)==sign(slope) else 0
                elif strategy=="breakout":
                    if tr>0 and delta>0 and slope>0 and 40*(rows[i]["close"]-max(b["high"] for b in h))>tr:
                        target=1
                    elif tr>0 and delta<0 and slope<0 and 40*(min(b["low"] for b in h)-rows[i]["close"])>tr:
                        target=-1
                    else:
                        target=pos if pos and sign(delta)==pos else 0
                else:
                    target=-sign(delta) if tr>0 and abs(slope)*2<tr and abs(delta)>2*tr else pos if pos and sign(delta)==-pos else 0
                change=abs(target-pos)
                turns+=change
                g=target*(rows[i+2]["close"]-rows[i+1]["close"])
                gross+=g
                net+=g-change*cost//2
                peak=max(peak,net)
                dd=max(dd,peak-net)
                pos=target
            turns+=abs(pos)
            net-=abs(pos)*cost//2
            dd=max(dd,peak-net)
            results.append(Screen(strategy,cost,turns//2,gross,net,dd))
    return tuple(results)
