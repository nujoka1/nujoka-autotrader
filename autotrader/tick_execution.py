"""Deterministic single-position offline quote replay. No broker access."""
from dataclasses import dataclass,asdict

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

@dataclass(frozen=True)
class EntryObservation:
    """Offline-only gate result; not a broker or risk authorization."""
    status: str
    reason: str
    selected_artifact_sha256s: tuple[str, ...]=()
    event_ids: tuple[str, ...]=()

    def __post_init__(self):
        import re
        if (type(self.status) is not str or self.status not in ("clear","blocked","unverified")
                or type(self.reason) is not str or not re.fullmatch(r"[a-z0-9_]{1,128}",self.reason)
                or type(self.selected_artifact_sha256s) is not tuple
                or len(self.selected_artifact_sha256s)>2
                or any(type(x) is not str or not re.fullmatch(r"[0-9a-f]{64}",x)
                       for x in self.selected_artifact_sha256s)
                or type(self.event_ids) is not tuple
                or any(type(x) is not str or not re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}",x)
                       for x in self.event_ids)):
            raise ValueError("invalid offline entry observation")


def _machine(intents,costs,*,entry_check=None):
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
    gate_records=[]
    rejected_signals=cancelled_entries=admitted_entries=0
    def observe(stamp):
        observation=entry_check(stamp)
        if type(observation) is not EntryObservation:
            raise ValueError("invalid entry gate result; abort experimental replay")
        return observation
    def record(action,intent,stamp,observation):
        gate_records.append({"action":action,"intent_ms":intent.ms,"observed_ms":stamp,
                             **asdict(observation)})
    tick=yield
    while tick is not None:
        if not isinstance(tick,Tick) or last is not None and tick.ms<last.ms:
            raise ValueError("invalid tick sequence")
        last=tick
        # Consume signals only as they become available.
        while order is not None and order.ms<=tick.ms:
            if position is not None or pending is not None:
                ignored+=1
            elif entry_check is not None:
                observation=observe(order.ms)
                if observation.status=="clear":
                    pending=order
                    record("signal_admitted",order,order.ms,observation)
                else:
                    rejected_signals+=1
                    record("signal_rejected",order,order.ms,observation)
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
            else:
                observation=observe(tick.ms) if entry_check is not None else None
                if observation is not None and observation.status!="clear":
                    cancelled_entries+=1
                    record("pending_cancelled",pending,tick.ms,observation)
                    pending=None
                elif tick.ms>pending.ms and tick.ms>=pending.ms+costs.latency_ms and tick.ask-tick.bid<=costs.max_spread_points:
                    price=(tick.ask if pending.side==1 else tick.bid)+pending.side*costs.slippage_points
                    if price<=0:
                        raise ValueError("invalid simulated entry")
                    position=(pending,tick.ms,price)
                    if observation is not None:
                        admitted_entries+=1
                        record("entry_admitted",pending,tick.ms,observation)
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
    result={"trades":tuple(trades),"realized_points":equity,"marked_points":marked if last is not None else 0,"max_marked_drawdown_points":drawdown,"open_position":position is not None,"pending_exit":exit_pending is not None,"pending_entry":pending is not None,"expired_entries":expired,"ignored_signals":ignored,"future_signals":remaining}
    if entry_check is not None:
        result["entry_gate"]={"rejected_signals":rejected_signals,"cancelled_entries":cancelled_entries,
                              "admitted_entries":admitted_entries,"records":tuple(gate_records)}
    return result

def replay_many(ticks,candidates,*,entry_checks=None):
    """Share validated ticks; gate all experimental candidates or none."""
    if entry_checks is not None and (type(entry_checks) is not dict
            or set(entry_checks)!=set(candidates) or not all(callable(v) for v in entry_checks.values())):
        raise ValueError("one explicit entry gate required per experimental candidate")
    machines={k:_machine(intents,costs,entry_check=None if entry_checks is None else entry_checks[k])
              for k,(intents,costs) in candidates.items()}
    if not machines:
        raise ValueError("empty experiment")
    try:
        for m in machines.values():
            next(m)
        for tick in ticks:
            for m in machines.values():
                m.send(tick)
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

