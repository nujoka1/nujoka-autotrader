"""Synthetic-only, in-memory AT-R002 lifecycle. Performs no filesystem IO."""
from dataclasses import dataclass
from enum import Enum
import json

from .development_boundary import parse_month
from .snapshot_plan import SnapshotPlan, canonical_json, valid_sha256, valid_size


class State(str, Enum):
    PLANNED = 'PLANNED'
    STAGING = 'STAGING'
    VERIFYING = 'VERIFYING'
    VERIFIED = 'VERIFIED'
    PUBLISHED = 'PUBLISHED'
    BLOCKED = 'BLOCKED'


_NEXT = {
    State.PLANNED: State.STAGING,
    State.STAGING: State.VERIFYING,
    State.VERIFYING: State.VERIFIED,
    State.VERIFIED: State.PUBLISHED,
}
_FLAGS = ('inventory_complete', 'permissions_checked', 'storage_checked',
          'development_only', 'synthetic_only')
_ROW_FIELDS = {
    'month', 'expected_sha256', 'staged_sha256', 'source_before_sha256',
    'source_after_sha256', 'source_bytes', 'staged_bytes',
}
_HASH_FIELDS = ('expected_sha256', 'staged_sha256', 'source_before_sha256',
                'source_after_sha256')


def validate_evidence(value, plan):
    """Bind synthetic observations exactly to an earlier frozen plan."""
    if type(plan) is not SnapshotPlan:
        raise ValueError('valid snapshot plan required')
    fingerprint = plan.fingerprint
    if type(value) is not dict or set(value) != {*_FLAGS, 'inventory', 'plan_sha256'}:
        raise ValueError('invalid evidence fields')
    if not valid_sha256(value['plan_sha256']) or value['plan_sha256'] != fingerprint:
        raise ValueError('evidence plan fingerprint mismatch')
    if any(value[k] is not True for k in _FLAGS):
        raise ValueError('all synthetic checks must pass')
    rows = value['inventory']
    if type(rows) is not list or len(rows) != len(plan.inventory):
        raise ValueError('inventory must exactly cover the plan')
    for row, expected in zip(rows, plan.inventory):
        if type(row) is not dict or set(row) != _ROW_FIELDS:
            raise ValueError('invalid inventory entry')
        parse_month(row['month'])
        if row['month'] != expected.month:
            raise ValueError('missing, duplicate, unexpected or unordered month')
        if any(not valid_sha256(row[k]) or row[k] != expected.expected_sha256
               for k in _HASH_FIELDS):
            raise ValueError('checksum mismatch or unstable source')
        if any(not valid_size(row[k]) or row[k] != expected.expected_bytes
               for k in ('source_bytes', 'staged_bytes')):
            raise ValueError('size does not match plan')
    return canonical_json(value)


@dataclass(frozen=True, slots=True)
class Lifecycle:
    state: State = State.PLANNED
    evidence: str = ''
    reason: str = ''
    plan: SnapshotPlan | None = None
    plan_sha256: str = ''

    @classmethod
    def begin(cls, plan):
        """Bind the plan before any staging transition."""
        try:
            if type(plan) is not SnapshotPlan:
                raise ValueError('invalid plan')
            return cls(plan=plan, plan_sha256=plan.fingerprint)
        except (ValueError, TypeError, AttributeError, OverflowError):
            return cls(State.BLOCKED, reason='invalid plan')

    def _bound_plan(self):
        if (type(self.plan) is not SnapshotPlan or not valid_sha256(self.plan_sha256)
                or self.plan.fingerprint != self.plan_sha256):
            raise ValueError('invalid plan binding')
        return self.plan

    def _validate_record(self):
        if (type(self.state) is not State or type(self.reason) is not str
                or type(self.evidence) is not str or type(self.plan_sha256) is not str):
            raise ValueError('invalid record fields')
        if self.state is State.BLOCKED:
            if not self.reason or self.evidence:
                raise ValueError('malformed blocked record')
            if self.plan is not None or self.plan_sha256:
                self._bound_plan()
            return
        plan = self._bound_plan()
        if self.reason:
            raise ValueError('unexpected reason')
        if self.state in (State.VERIFIED, State.PUBLISHED):
            if validate_evidence(json.loads(self.evidence), plan) != self.evidence:
                raise ValueError('invalid or noncanonical stored evidence')
        elif self.evidence:
            raise ValueError('unexpected evidence')

    def _blocked(self, reason):
        try:
            plan = self._bound_plan()
            return Lifecycle(State.BLOCKED, reason=reason, plan=plan,
                             plan_sha256=self.plan_sha256)
        except (ValueError, TypeError, AttributeError, OverflowError):
            return Lifecycle(State.BLOCKED, reason=reason)

    def report(self):
        try:
            self._validate_record()
            state, reason, fingerprint = self.state.value, self.reason, self.plan_sha256
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
            state, reason, fingerprint = State.BLOCKED.value, 'invalid lifecycle record', ''
        return dict(state=state, reason=reason, plan_sha256=fingerprint,
                    synthetic_only=True, dataset_provenance_verified=False,
                    research_authorized=False, trading_authorized=False,
                    filesystem_publication_verified=False,
                    crash_durability_verified=False, immutable_custody_verified=False)

    def advance(self, target, evidence=None):
        """Revalidate the record and plan, then advance or return BLOCKED.

        No persistent security boundary is established by this in-memory model.
        Callers must retain the returned record.
        """
        try:
            self._validate_record()
            if type(target) is not State:
                raise ValueError('invalid target state')
            if self.state is State.BLOCKED:
                return self
            if target is State.BLOCKED:
                return self._blocked('explicit block')
            if _NEXT.get(self.state) is not target:
                return self._blocked('prohibited transition')
            plan = self._bound_plan()
            encoded = ''
            if target in (State.VERIFIED, State.PUBLISHED):
                encoded = validate_evidence(evidence, plan)
                if target is State.PUBLISHED and encoded != self.evidence:
                    raise ValueError('publication evidence changed')
            elif evidence is not None:
                raise ValueError('unexpected evidence')
            return Lifecycle(target, encoded, plan=plan, plan_sha256=self.plan_sha256)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
            return self._blocked('invalid record or evidence')


def classify_recovery(state, *, staged_present, published_present):
    """Classify supplied observations only. Never resume, promote or delete."""
    if (type(state) is not State or type(staged_present) is not bool
            or type(published_present) is not bool):
        return 'BLOCKED_REVIEW'
    if state is State.PLANNED and not staged_present and not published_present:
        return 'UNSTARTED'
    return 'BLOCKED_REVIEW'
