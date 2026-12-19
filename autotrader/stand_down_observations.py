"""Synthetic monitoring inputs; provenance labels are not authentication."""
from dataclasses import dataclass
from decimal import Decimal
from .supervisor_health import counter

def amount(value, *, positive=False, nonnegative=False):
    if type(value) is not Decimal or not value.is_finite():
        raise ValueError("finite Decimal required")
    parts=value.as_tuple()
    if len(parts.digits)>24 or not -12<=parts.exponent<=12 or value.copy_abs()>Decimal("1000000000000"):
        raise ValueError("amount outside fixture bounds")
    if (positive and value<=0) or (nonnegative and value<0):
        raise ValueError("invalid amount sign")

def digest(value):
    if type(value) is not str or len(value)!=64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("lowercase SHA256 required")

def identity(value):
    if type(value) is not str or not 1<=len(value)<=128 or not value.isascii() or not all(c.isalnum() or c in "-_." for c in value):
        raise ValueError("invalid identity")

@dataclass(frozen=True)
class ObservationStamp:
    account_id: str
    sequence: int
    observed_ms: int
    available_ms: int
    source_sha256: str

    def __post_init__(self):
        identity(self.account_id)
        for value in (self.sequence,self.observed_ms,self.available_ms):
            counter(value)
        if self.observed_ms>self.available_ms:
            raise ValueError("availability precedes observation")
        digest(self.source_sha256)

@dataclass(frozen=True)
class EquityObservation:
    stamp: ObservationStamp
    equity_usd: Decimal
    includes_unrealized: bool
    cash_flows_reconciled: bool

    def __post_init__(self):
        if type(self.stamp) is not ObservationStamp:
            raise ValueError("typed stamp required")
        amount(self.equity_usd)
        if type(self.includes_unrealized) is not bool or type(self.cash_flows_reconciled) is not bool:
            raise ValueError("strict observation flags required")

    @property
    def trading_authorized(self):
        return False

@dataclass(frozen=True)
class CostObservation:
    stamp: ObservationStamp
    execution_id: str
    units: int
    cost_usd: Decimal
    definition_sha256: str

    def __post_init__(self):
        if type(self.stamp) is not ObservationStamp:
            raise ValueError("typed stamp required")
        identity(self.execution_id)
        if type(self.units) is not int or not 1<=self.units<=1000000000:
            raise ValueError("invalid executed units")
        amount(self.cost_usd,nonnegative=True)
        digest(self.definition_sha256)

    @property
    def trading_authorized(self):
        return False
