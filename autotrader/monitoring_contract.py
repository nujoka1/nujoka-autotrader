"""Offline monitoring identity contracts; hashes do not authenticate evidence."""
from dataclasses import dataclass, asdict
from decimal import Decimal
from hashlib import sha256
from .risk_receipt import _encode
from .risk_gate import Policy
from .stand_down_baselines import EquityBaseline, CostBaseline
from .stand_down_observations import amount, digest
from .supervisor_health import counter

@dataclass(frozen=True)
class MonitoringConfig:
    policy: Policy
    equity: EquityBaseline
    cost: CostBaseline

    def __post_init__(self):
        if type(self.policy) is not Policy or type(self.equity) is not EquityBaseline or type(self.cost) is not CostBaseline:
            raise ValueError("typed configuration required")
        if self.equity.account_id != self.cost.account_id:
            raise ValueError("account mismatch")

    def canonical(self):
        return _encode({"protocol":"monitoring_config_v1","synthetic_only":True,
                        "trading_authorized":False,"config":asdict(self)})

    @property
    def sha256(self):
        return sha256(self.canonical()).hexdigest()

@dataclass(frozen=True)
class MonitoringState:
    config_sha256: str
    baseline: EquityBaseline
    equity_sequence: int | None = None
    cost_sequence: int | None = None
    event_count: int = 0

    def __post_init__(self):
        digest(self.config_sha256)
        if type(self.baseline) is not EquityBaseline:
            raise ValueError("typed equity baseline required")
        for sequence in (self.equity_sequence,self.cost_sequence):
            if sequence is not None:
                counter(sequence)
        counter(self.event_count)
        if self.event_count>10000:
            raise ValueError("event capacity exceeded")
        if self.event_count < sum(s is not None for s in (self.equity_sequence,self.cost_sequence)):
            raise ValueError("inconsistent event count")
        if self.event_count and self.equity_sequence is None and self.cost_sequence is None:
            raise ValueError("missing stream checkpoint")

    @classmethod
    def initial(cls,config):
        if type(config) is not MonitoringConfig:
            raise ValueError("typed configuration required")
        return cls(config.sha256,config.equity)

    def canonical(self):
        return _encode({"protocol":"monitoring_state_v1","halted":True,
                        "trading_authorized":False,"state":asdict(self)})

    @property
    def sha256(self):
        return sha256(self.canonical()).hexdigest()

    @property
    def trading_authorized(self):
        return False
