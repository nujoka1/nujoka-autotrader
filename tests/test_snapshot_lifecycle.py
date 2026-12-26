"""No disk fixtures, market data, permissions or connectivity."""
import copy
import itertools
import unittest
from autotrader.snapshot_lifecycle import Lifecycle, State, classify_recovery
from autotrader.snapshot_plan import SnapshotPlan


def plan():
    return SnapshotPlan.from_inventory([dict(month="2024-12", expected_sha256="a"*64,
                                             expected_bytes=10)])


def evidence():
    return dict(plan_sha256=plan().fingerprint, inventory_complete=True, permissions_checked=True,
                storage_checked=True, development_only=True, synthetic_only=True,
                inventory=[dict(month='2024-12', expected_sha256='a'*64,
                                staged_sha256='a'*64, source_before_sha256='a'*64,
                                source_after_sha256='a'*64,
                                source_bytes=10, staged_bytes=10)])


class SnapshotLifecycleTests(unittest.TestCase):
    def verifying(self):
        return Lifecycle.begin(plan()).advance(State.STAGING).advance(State.VERIFYING)

    def test_valid_path_and_denials(self):
        record = self.verifying().advance(State.VERIFIED, evidence())
        self.assertEqual(record.state, State.VERIFIED)
        record = record.advance(State.PUBLISHED, evidence())
        self.assertEqual(record.state, State.PUBLISHED)
        for key, value in record.report().items():
            if key.endswith(('_authorized', '_verified')):
                self.assertIs(value, False)

    def test_every_transition(self):
        chain = [State.PLANNED, State.STAGING, State.VERIFYING,
                 State.VERIFIED, State.PUBLISHED]
        legal = set(zip(chain, chain[1:]))
        for source, target in itertools.product(State, repeat=2):
            with self.subTest(source=source, target=target):
                from autotrader.snapshot_lifecycle import validate_evidence
                r = Lifecycle(source, validate_evidence(evidence(), plan())
                              if source in (State.VERIFIED, State.PUBLISHED) else '',
                              reason='test block' if source is State.BLOCKED else '',
                              plan=plan(), plan_sha256=plan().fingerprint)
                result = r.advance(target, evidence() if target in (State.VERIFIED, State.PUBLISHED) else None)
                self.assertEqual(result.state, target if (source, target) in legal else State.BLOCKED)

    def test_missing_and_unknown_fields(self):
        cases = [None, [], {}, True]
        for key in evidence():
            item = evidence()
            del item[key]
            cases.append(item)
        item = evidence()
        item['research_authorized'] = True
        cases.append(item)
        for item in cases:
            with self.subTest(item=item):
                self.assertEqual(self.verifying().advance(State.VERIFIED, item).state, State.BLOCKED)

    def test_malformed_checks_inventory_and_rows(self):
        cases = []
        for key in evidence():
            if key not in ('inventory', 'plan_sha256'):
                for value in (False, 1, 'true', None):
                    item = evidence()
                    item[key] = value
                    cases.append(item)
        for value in ([], {}, [None], [evidence()['inventory'][0]]*2):
            item = evidence()
            item['inventory'] = value
            cases.append(item)
        row = evidence()['inventory'][0]
        for key in row:
            item = evidence()
            del item['inventory'][0][key]
            cases.append(item)
        for key, value in [('month', '2025-01'), ('month', '2024-1'),
                           ('source_before_sha256', 'b'*64), ('staged_sha256', 'x'*64),
                           ('source_bytes', True), ('staged_bytes', -1),
                           ('staged_bytes', 11), ('expected_sha256', None)]:
            item = evidence()
            item['inventory'][0][key] = value
            cases.append(item)
        for item in cases:
            with self.subTest(item=item):
                self.assertEqual(self.verifying().advance(State.VERIFIED, item).state, State.BLOCKED)

    def test_publication_rechecks_and_binds_evidence(self):
        item = evidence()
        record = self.verifying().advance(State.VERIFIED, item)
        original = copy.deepcopy(item)
        item['inventory'][0]['month'] = '2024-11'
        self.assertEqual(record.advance(State.PUBLISHED, item).state, State.BLOCKED)
        self.assertEqual(record.advance(State.PUBLISHED).state, State.BLOCKED)
        self.assertEqual(record.advance(State.PUBLISHED, original).state, State.PUBLISHED)

    def test_invalid_states_and_early_evidence(self):
        self.assertEqual(Lifecycle.begin(plan()).advance('STAGING').state, State.BLOCKED)
        self.assertEqual(Lifecycle('UNKNOWN').advance(State.STAGING).state, State.BLOCKED)
        self.assertEqual(Lifecycle.begin(plan()).advance(State.STAGING, evidence()).state, State.BLOCKED)

    def test_all_interruption_observations(self):
        for state, staged, published in itertools.product(State, (False, True), (False, True)):
            expected = 'UNSTARTED' if state is State.PLANNED and not staged and not published else 'BLOCKED_REVIEW'
            self.assertEqual(classify_recovery(state, staged_present=staged, published_present=published), expected)
        for state, staged, published in [('UNKNOWN', False, False), (State.PLANNED, 0, False), (State.PUBLISHED, False, None)]:
            self.assertEqual(classify_recovery(state, staged_present=staged, published_present=published), 'BLOCKED_REVIEW')
