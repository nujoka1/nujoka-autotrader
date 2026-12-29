"""Immutable synthetic inventory contract. No data access or provenance claim."""
from dataclasses import dataclass
import hashlib
import json
import re

from .development_boundary import parse_month


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def valid_sha256(value):
    return type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def valid_size(value):
    return type(value) is int and value >= 0


@dataclass(frozen=True, slots=True)
class PlanEntry:
    month: str
    expected_sha256: str
    expected_bytes: int

    def __post_init__(self):
        self.validate()

    def validate(self):
        parse_month(self.month)
        if not valid_sha256(self.expected_sha256) or not valid_size(self.expected_bytes):
            raise ValueError('invalid expected checksum or size')


@dataclass(frozen=True, slots=True)
class SnapshotPlan:
    """Versioned, ordered synthetic plan supplied separately from observations.

    One aggregate artifact is represented per development month. The caller
    chooses the allowed subset before staging. It is not a custody authority.
    """
    inventory: tuple[PlanEntry, ...]
    version: int = 1

    def __post_init__(self):
        self.validate()

    @classmethod
    def from_inventory(cls, rows, *, version=1):
        """Copy exact expected-inventory fields; retain no caller containers."""
        if type(rows) not in (list, tuple):
            raise ValueError('inventory must be a list or tuple')
        entries = []
        for row in rows:
            if type(row) is not dict or set(row) != {
                'month', 'expected_sha256', 'expected_bytes'
            }:
                raise ValueError('invalid plan entry fields')
            entries.append(PlanEntry(**row))
        return cls(tuple(entries), version)

    def validate(self):
        if type(self.version) is not int or self.version != 1:
            raise ValueError('unsupported snapshot plan version')
        if type(self.inventory) is not tuple or not self.inventory:
            raise ValueError('nonempty immutable inventory required')
        months = []
        for entry in self.inventory:
            if type(entry) is not PlanEntry:
                raise ValueError('invalid plan entry type')
            entry.validate()
            months.append(entry.month)
        if months != sorted(set(months)):
            raise ValueError('plan months must be ordered and unique')

    def canonical(self):
        self.validate()
        return canonical_json({
            'schema': 'autotrader.synthetic_snapshot_plan',
            'version': self.version,
            'inventory': [
                {'month': e.month, 'expected_sha256': e.expected_sha256,
                 'expected_bytes': e.expected_bytes}
                for e in self.inventory
            ],
        })

    @property
    def fingerprint(self):
        return hashlib.sha256(self.canonical().encode('utf-8')).hexdigest()
