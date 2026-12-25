"""Synthetic-only, in-memory AT-R002 lifecycle. Performs no filesystem IO."""
from dataclasses import dataclass
from enum import Enum
import json
import re

from .development_boundary import parse_month


class State(str, Enum):
    PLANNED = 'PLANNED'
    STAGING = 'STAGING'
    VERIFYING = 'VERIFYING'
    VERIFIED = 'VERIFIED'
    PUBLISHED = 'PUBLISHED'
    BLOCKED = 'BLOCKED'


_NEXT = dict(zip(list(State)[:4], list(State)[1:5]))
_FLAGS = ('inventory_complete', 'permissions_checked', 'storage_checked',
          'development_only', 'synthetic_only')


def validate_evidence(value):
    """Validate assertions about synthetic bytes, never attest real custody.

    Inventory entries bind a unique development month to expected, staged and
    before/after source SHA256 values and equal nonnegative byte counts.
    All keys are mandatory and unknown fields are rejected.
    """
    if type(value) is not dict or set(value) != {*_FLAGS, 'inventory'}:
        raise ValueError('invalid evidence fields')
    if any(value[k] is not True for k in _FLAGS):
        raise ValueError('all synthetic checks must pass')
    rows = value['inventory']
    if type(rows) is not list or not rows:
        raise ValueError('nonempty inventory required')
    months = []
    for row in rows:
        if type(row) is not dict or set(row) != {
            'month', 'expected_sha256', 'staged_sha256', 'source_before_sha256',
            'source_after_sha256', 'source_bytes', 'staged_bytes'
        }:
            raise ValueError('invalid inventory entry')
        parse_month(row['month'])
        months.append(row['month'])
        hashes = [row[k] for k in row if k.endswith('_sha256')]
        if any(type(h) is not str or re.fullmatch('[0-9a-f]{64}', h) is None for h in hashes):
            raise ValueError('invalid checksum')
        if len(set(hashes)) != 1:
            raise ValueError('checksum mismatch or unstable source')
        sizes = [row['source_bytes'], row['staged_bytes']]
        if any(type(n) is not int or n < 0 for n in sizes) or sizes[0] != sizes[1]:
            raise ValueError('invalid or inconsistent size')
    if months != sorted(set(months)):
        raise ValueError('inventory must be ordered and unique')
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


@dataclass(frozen=True)
class Lifecycle:
    state: State = State.PLANNED
    evidence: str = ''
    reason: str = ''

    def report(self):
        return dict(state=self.state.value, reason=self.reason, synthetic_only=True,
                    dataset_provenance_verified=False, research_authorized=False,
                    trading_authorized=False, filesystem_publication_verified=False,
                    crash_durability_verified=False, immutable_custody_verified=False)

    def advance(self, target, evidence=None):
        """Any invalid request returns a terminal BLOCKED record.

        Callers must retain the returned immutable value. There is no persistence
        or security boundary against a caller constructing records directly.
        """
        if type(self.state) is not State or type(target) is not State:
            return Lifecycle(State.BLOCKED, reason='invalid state')
        if target is State.BLOCKED:
            return Lifecycle(State.BLOCKED, reason='explicit block')
        if _NEXT.get(self.state) is not target:
            return Lifecycle(State.BLOCKED, reason='prohibited transition')
        try:
            if target in (State.VERIFIED, State.PUBLISHED):
                encoded = validate_evidence(evidence)
                if target is State.PUBLISHED and encoded != self.evidence:
                    raise ValueError('publication evidence changed')
                return Lifecycle(target, encoded)
            if evidence is not None or self.evidence:
                raise ValueError('unexpected evidence')
            return Lifecycle(target)
        except (ValueError, TypeError, KeyError, OverflowError):
            return Lifecycle(State.BLOCKED, reason='invalid or missing evidence')


def classify_recovery(state, *, staged_present, published_present):
    """Classify supplied observations only. Never resume, promote or delete.

    Even a claimed PUBLISHED state needs independent physical reconciliation.
    Unknown observations and all interrupted states require manual review.
    """
    if (type(state) is not State or type(staged_present) is not bool
            or type(published_present) is not bool):
        return 'BLOCKED_REVIEW'
    if state is State.PLANNED and not staged_present and not published_present:
        return 'UNSTARTED'
    return 'BLOCKED_REVIEW'
