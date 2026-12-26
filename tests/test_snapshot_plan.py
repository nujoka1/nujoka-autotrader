"""Synthetic-only tests for frozen plan and lifecycle evidence binding."""
import copy
import hashlib
import json
from dataclasses import FrozenInstanceError, replace
import unittest

from autotrader.snapshot_lifecycle import Lifecycle, State, validate_evidence
from autotrader.snapshot_plan import PlanEntry, SnapshotPlan


def inventory():
    return [
        dict(month='2016-12', expected_sha256='a'*64, expected_bytes=7),
        dict(month='2024-12', expected_sha256='b'*64, expected_bytes=13),
    ]


def evidence(plan):
    return dict(
        inventory_complete=True, permissions_checked=True, storage_checked=True,
        development_only=True, synthetic_only=True, plan_sha256=plan.fingerprint,
        inventory=[
            dict(month=e.month, expected_sha256=e.expected_sha256,
                 staged_sha256=e.expected_sha256, source_before_sha256=e.expected_sha256,
                 source_after_sha256=e.expected_sha256,
                 source_bytes=e.expected_bytes, staged_bytes=e.expected_bytes)
            for e in plan.inventory
        ],
    )


def at_verifying(plan):
    return Lifecycle.begin(plan).advance(State.STAGING).advance(State.VERIFYING)


class SnapshotPlanTests(unittest.TestCase):
    def test_deterministic_versioned_fingerprint(self):
        rows = inventory()
        plan = SnapshotPlan.from_inventory(rows)
        reordered_keys = [dict(reversed(list(row.items()))) for row in rows]
        self.assertEqual(plan.fingerprint, SnapshotPlan.from_inventory(reordered_keys).fingerprint)
        expected = ('{"inventory":[{"expected_bytes":7,"expected_sha256":"' + 'a'*64
                    + '","month":"2016-12"},{"expected_bytes":13,"expected_sha256":"' + 'b'*64
                    + '","month":"2024-12"}],"schema":"autotrader.synthetic_snapshot_plan","version":1}')
        self.assertEqual(plan.canonical(), expected)
        self.assertEqual(plan.fingerprint, hashlib.sha256(expected.encode('utf-8')).hexdigest())
        for key, value in [('month', '2024-11'), ('expected_bytes', 14),
                           ('expected_sha256', 'c'*64)]:
            changed = inventory()
            changed[1][key] = value
            self.assertNotEqual(SnapshotPlan.from_inventory(changed).fingerprint, plan.fingerprint)

    def test_caller_container_mutation_and_frozen_fields(self):
        rows = inventory()
        plan = SnapshotPlan.from_inventory(rows)
        digest = plan.fingerprint
        rows[0]['expected_bytes'] = 999
        rows.clear()
        self.assertEqual(plan.inventory[0].expected_bytes, 7)
        self.assertEqual(plan.fingerprint, digest)
        with self.assertRaises(FrozenInstanceError):
            plan.version = 2
        with self.assertRaises(FrozenInstanceError):
            plan.inventory[0].expected_bytes = 999

    def test_invalid_plan_schema(self):
        for rows in (None, {}, [], [None], [inventory()[0]]*2,
                     list(reversed(inventory()))):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                SnapshotPlan.from_inventory(rows)
        for version in (True, '1', 0, 2, None):
            with self.subTest(version=version), self.assertRaises(ValueError):
                SnapshotPlan.from_inventory(inventory(), version=version)
        for key in inventory()[0]:
            changed = inventory()
            del changed[0][key]
            with self.assertRaises(ValueError):
                SnapshotPlan.from_inventory(changed)
        extra = inventory()
        extra[0]['actual_bytes'] = 7
        with self.assertRaises(ValueError):
            SnapshotPlan.from_inventory(extra)
        for key, value in [('month', '2025-01'), ('month', '2016-11'),
                           ('month', '2024-1'), ('month', None),
                           ('expected_sha256', 'A'*64), ('expected_sha256', 'a'*63),
                           ('expected_bytes', -1), ('expected_bytes', True),
                           ('expected_bytes', 2.0)]:
            changed = inventory()
            changed[0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                SnapshotPlan.from_inventory(changed)

    def test_direct_constructor_rejects_mutable_or_malformed_entries(self):
        for entries in ([PlanEntry(**inventory()[0])], (inventory()[0],), ()):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                SnapshotPlan(entries)

    def test_strict_inventory_evidence(self):
        plan = SnapshotPlan.from_inventory(inventory())
        observed = evidence(plan)
        for rows in ([], observed['inventory'][:1], list(reversed(observed['inventory'])),
                     [observed['inventory'][0]]*2, observed['inventory']+[observed['inventory'][0]]):
            changed = dict(observed, inventory=rows)
            with self.subTest(rows=rows):
                self.assertEqual(at_verifying(plan).advance(State.VERIFIED, changed).state,
                                 State.BLOCKED)
        for month in ('2017-01', '2025-01', '2024-1'):
            changed = copy.deepcopy(observed)
            changed['inventory'][1]['month'] = month
            self.assertEqual(at_verifying(plan).advance(State.VERIFIED, changed).state,
                             State.BLOCKED)

    def test_all_observations_agree_but_conflict_with_frozen_plan(self):
        plan = SnapshotPlan.from_inventory(inventory())
        observed = evidence(plan)
        for row in observed['inventory']:
            for key in row:
                if key.endswith('_sha256'):
                    row[key] = 'c'*64
        self.assertEqual(at_verifying(plan).advance(State.VERIFIED, observed).state,
                         State.BLOCKED)
        observed = evidence(plan)
        observed['inventory'][0].update(source_bytes=8, staged_bytes=8)
        self.assertEqual(at_verifying(plan).advance(State.VERIFIED, observed).state,
                         State.BLOCKED)

    def test_substituted_plan_and_invalid_fingerprints(self):
        plan = SnapshotPlan.from_inventory(inventory())
        different = SnapshotPlan.from_inventory(inventory()[:1])
        self.assertEqual(at_verifying(plan).advance(State.VERIFIED, evidence(different)).state,
                         State.BLOCKED)
        for value in (None, 0, False, 'x'*64, '0'*64, plan.fingerprint.upper()):
            changed = dict(evidence(plan), plan_sha256=value)
            with self.subTest(value=value):
                self.assertEqual(at_verifying(plan).advance(State.VERIFIED, changed).state,
                                 State.BLOCKED)
        tampered = replace(at_verifying(plan), plan=different)
        self.assertEqual(tampered.advance(State.VERIFIED, evidence(different)).state,
                         State.BLOCKED)
        self.assertEqual(tampered.report()['state'], 'BLOCKED')

    def test_binding_retained_through_all_transitions_and_block(self):
        plan = SnapshotPlan.from_inventory(inventory())
        observed = evidence(plan)
        record = Lifecycle.begin(plan)
        for state in (State.STAGING, State.VERIFYING, State.VERIFIED, State.PUBLISHED):
            record = record.advance(state, observed if state in (State.VERIFIED, State.PUBLISHED) else None)
            self.assertIs(record.state, state)
            self.assertIs(record.plan, plan)
            self.assertEqual(record.plan_sha256, plan.fingerprint)
            self.assertEqual(record.report()['plan_sha256'], plan.fingerprint)
            self.assertIs(record.report()['research_authorized'], False)
        blocked = record.advance(State.PUBLISHED, observed)
        self.assertEqual(blocked.state, State.BLOCKED)
        self.assertEqual(blocked.plan_sha256, plan.fingerprint)
        self.assertEqual(blocked.advance(State.STAGING), blocked)

    def test_stored_evidence_is_immutable_and_revalidated(self):
        plan = SnapshotPlan.from_inventory(inventory())
        observed = evidence(plan)
        record = at_verifying(plan).advance(State.VERIFIED, observed)
        expected = validate_evidence(observed, plan)
        observed['inventory'][0]['source_bytes'] = 100
        self.assertEqual(record.evidence, expected)
        self.assertEqual(record.advance(State.PUBLISHED, observed).state, State.BLOCKED)
        self.assertEqual(record.advance(State.PUBLISHED, evidence(plan)).state, State.PUBLISHED)
        for invalid in ('{}', '', expected+' ', json.dumps(evidence(plan), indent=2)):
            forged = replace(record, evidence=invalid)
            self.assertEqual(forged.advance(State.PUBLISHED, evidence(plan)).state, State.BLOCKED)
            self.assertEqual(forged.report()['state'], 'BLOCKED')

    def test_invalid_records_report_denial_without_raising(self):
        plan = SnapshotPlan.from_inventory(inventory())
        valid = Lifecycle.begin(plan)
        for record in (Lifecycle(), Lifecycle('UNKNOWN'), Lifecycle(State.PUBLISHED),
                       replace(valid, reason='unexpected'), replace(valid, evidence={}),
                       replace(valid, plan_sha256=None), replace(valid, plan=object()),
                       Lifecycle(State.BLOCKED), Lifecycle(State.BLOCKED, evidence='bad', reason='blocked'),
                       Lifecycle.begin(None)):
            with self.subTest(record=record):
                report = record.report()
                self.assertEqual(report['state'], 'BLOCKED')
                for key, value in report.items():
                    if key.endswith(('_authorized', '_verified')):
                        self.assertIs(value, False)
                self.assertEqual(record.advance(State.STAGING).state, State.BLOCKED)

    def test_no_plan_no_transition(self):
        self.assertEqual(Lifecycle().advance(State.STAGING).state, State.BLOCKED)
        self.assertEqual(Lifecycle.begin({'inventory': inventory()}).state, State.BLOCKED)


if __name__ == '__main__':
    unittest.main()
