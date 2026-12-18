"""Deterministic single-position offline quote replay. No broker access."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Tick:
    ms: int
    bid: int
    ask: int
    def __post_init__(self):
        if any(type(x) is not int for x in (self.ms,self.bid,self.ask)) or not 0<=self.ms or not 0<self.bid<=self.ask:
            raise ValueError("invalid tick")

@dataclass(frozen=True)
class Intent:
    ms: int
    side: int
    stop_points: int
    target_points: int
    def __post_init__(self):
        if any(type(x) is not int for x in (self.ms,self.side,self.stop_points,self.target_points)) or self.ms<0 or self.side not in (-1,1) or min(self.stop_points,self.target_points)<=0:
            raise ValueError("invalid intent")

@dataclass(frozen=True)
class Costs:
    latency_ms: int=100
    slippage_points: int=2
    commission_points: int=3
    max_spread_points: int=30
    entry_expiry_ms: int=5000
    def __post_init__(self):
        vals=(self.latency_ms,self.slippage_points,self.commission_points,self.max_spread_points,self.entry_expiry_ms)
        if any(type(x) is not int or x<0 for x in vals) or self.latency_ms>=self.entry_expiry_ms:
            raise ValueError("invalid costs")

@dataclass(frozen=True)
class Trade:
    entry_ms: int
    exit_ms: int
    side: int
    entry: int
    exit: int
    reason: str
    gross_points: int
    net_points: int

def _machine(intents,costs):
    """Signals precomputed causally by caller; timestamps are availability times.
    One unit of exposure, one position; no queued signals while invested.
    Entry and triggered exit execute at first eligible subsequent quote.
    Open positions are marked separately, never silently counted as closed.
    """
    orders=iter(intents)
    previous_order=-1
    def advance():
        nonlocal previous_order
        order=next(orders,None)
        if order is not None:
            if not isinstance(order,Intent) or order.ms<=previous_order:
                raise ValueError("nonincreasing intent times")
            previous_order=order.ms
        return order
    order=advance()
    pending=None
    position=None
    exit_pending=None
    last=None
    trades=[]
    expired=ignored=0
    equity=peak=drawdown=0
    tick=yield
    while tick is not None:
        if not isinstance(tick,Tick) or last is not None and tick.ms<last.ms:
            raise ValueError("invalid tick sequence")
        last=tick
        # Consume signals only as they become available.
        while order is not None and order.ms<=tick.ms:
            if position is not None or pending is not None:
                ignored+=1
            else:
                pending=order
            order=advance()
        if position is not None:
            intent,entry_ms,entry=position
            mark=tick.bid if intent.side==1 else tick.ask
            move=intent.side*(mark-entry)
            if exit_pending is None:
                if move<=-intent.stop_points:
                    exit_pending=(tick.ms,"stop")
                elif move>=intent.target_points:
                    exit_pending=(tick.ms,"target")
            if exit_pending is not None and tick.ms>exit_pending[0] and tick.ms>=exit_pending[0]+costs.latency_ms:
                price=mark-intent.side*costs.slippage_points
                if price<=0:
                    raise ValueError("invalid simulated exit")
                gross=intent.side*(price-entry)
                net=gross-costs.commission_points
                trades.append(Trade(entry_ms,tick.ms,intent.side,entry,price,exit_pending[1],gross,net))
                equity+=net
                position=exit_pending=None
        elif pending is not None:
            if tick.ms>pending.ms+costs.entry_expiry_ms:
                expired+=1
                pending=None
            elif tick.ms>pending.ms and tick.ms>=pending.ms+costs.latency_ms and tick.ask-tick.bid<=costs.max_spread_points:
                price=(tick.ask if pending.side==1 else tick.bid)+pending.side*costs.slippage_points
                if price<=0:
                    raise ValueError("invalid simulated entry")
                position=(pending,tick.ms,price)
                pending=None
        marked=equity
        if position is not None:
            intent,_,entry=position
            liquidation=(tick.bid if intent.side==1 else tick.ask)-intent.side*costs.slippage_points
            marked+=intent.side*(liquidation-entry)-costs.commission_points
        peak=max(peak,marked)
        drawdown=max(drawdown,peak-marked)
        tick=yield
    remaining=int(order is not None)
    while order is not None:
        order=advance()
        remaining+=int(order is not None)
    return {"trades":tuple(trades),"realized_points":equity,"marked_points":marked if last is not None else 0,"max_marked_drawdown_points":drawdown,"open_position":position is not None,"pending_exit":exit_pending is not None,"pending_entry":pending is not None,"expired_entries":expired,"ignored_signals":ignored,"future_signals":remaining}

def replay_many(ticks,candidates,*,extra_spread_points=None):
    """Share quotes; optional symmetric spread widening by candidate.

    Widen both sides without modifying the historical mid or signal stream.
    Only even nonnegative additional spread points are supported.
    """
    spread = ({k: 0 for k in candidates} if extra_spread_points is None
              else dict(extra_spread_points))
    if spread.keys() != candidates.keys() or any(
            type(v) is not int or v < 0 or v % 2 for v in spread.values()):
        raise ValueError("invalid spread scenario mapping")
    widths = set(spread.values())
    unstressed = widths == {0}
    machines={k:_machine(intents,costs) for k,(intents,costs) in candidates.items()}
    if not machines:
        raise ValueError("empty experiment")
    try:
        for m in machines.values():
            next(m)
        for tick in ticks:
            if unstressed:
                for m in machines.values():
                    m.send(tick)
            else:
                if not isinstance(tick, Tick):
                    raise ValueError("invalid tick")
                quotes = {w: Tick(tick.ms, tick.bid-w//2, tick.ask+w//2)
                          if w else tick for w in widths}
                for key, machine in machines.items():
                    machine.send(quotes[spread[key]])
        results={}
        for key,m in machines.items():
            try:
                m.send(None)
            except StopIteration as stop:
                results[key]=stop.value
            else:
                raise RuntimeError("machine did not terminate")
        return results
    finally:
        for m in machines.values():
            m.close()

def replay(ticks,intents,costs=Costs()):
    return replay_many(ticks,{"single":(intents,costs)})["single"]

