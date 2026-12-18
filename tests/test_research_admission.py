import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from autotrader.candidate_spec import candidates, candidate_id
from autotrader.research_admission import (
    CalendarSnapshot, ScheduledEvent, assess_news, review_proposal, normalize_local_time,
    DEVELOPMENT_END, NEWS_WINDOW, MAX_CALENDAR_AGE,
)


class ResearchAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2018, 1, 12, 13, 30, tzinfo=timezone.utc)
        self.a = CalendarSnapshot("source-a", "a" * 64, self.now - timedelta(minutes=5),
                                  self.now - timedelta(hours=1),
                                  self.now + timedelta(hours=1), ())
        self.b = replace(self.a, source_id="source-b", artifact_sha256="b" * 64)

    def assess(self, a=None, b=None):
        return assess_news(self.now, self.a if a is None else a, self.b if b is None else b)

    def test_agreed_empty_schedule_is_observation_not_authority(self):
        result = self.assess()
        self.assertEqual(result.status, "clear")
        self.assertFalse(result.trading_authorized)

    def test_inclusive_pre_and_post_release_boundaries(self):
        for offset in (-NEWS_WINDOW, timedelta(0), NEWS_WINDOW):
            with self.subTest(offset=offset):
                e = ScheduledEvent("fixture-release", "USD", "high", self.now + offset)
                result = self.assess(replace(self.a, events=(e,)), replace(self.b, events=(e,)))
                self.assertEqual(result.status, "blocked")
                self.assertEqual(result.event_ids, ("fixture-release",))
                self.assertFalse(result.trading_authorized)

    def test_outside_window_and_unrelated_currency(self):
        events = (
            ScheduledEvent("before", "EUR", "high", self.now - NEWS_WINDOW - timedelta(microseconds=1)),
            ScheduledEvent("after", "USD", "high", self.now + NEWS_WINDOW + timedelta(microseconds=1)),
            ScheduledEvent("unrelated", "JPY", "high", self.now),
        )
        self.assertEqual(self.assess(replace(self.a, events=events),
                                     replace(self.b, events=events)).status, "clear")

    def test_disagreement_even_on_impact_or_release_time_fails_closed(self):
        e = ScheduledEvent("fixture-release", "EUR", "high", self.now)
        a = replace(self.a, events=(e,))
        for events in ((), (replace(e, impact="medium"),),
                       (replace(e, scheduled_utc=self.now + timedelta(minutes=1)),)):
            with self.subTest(events=events):
                result = self.assess(a, replace(self.b, events=events))
                self.assertEqual(result.status, "unverified")
                self.assertEqual(result.reason, "calendar_disagreement")

    def test_missing_future_stale_or_incomplete_evidence_rejected(self):
        cases = (replace(self.a, available_utc=self.now + timedelta(microseconds=1)),
                 replace(self.a, available_utc=self.now - MAX_CALENDAR_AGE - timedelta(microseconds=1)),
                 replace(self.a, coverage_start_utc=self.now - NEWS_WINDOW + timedelta(microseconds=1)),
                 replace(self.a, coverage_end_utc=self.now + NEWS_WINDOW - timedelta(microseconds=1)),
                 replace(self.a, artifact_sha256="not-a-hash"),
                 replace(self.a, available_utc=self.now.replace(tzinfo=None)))
        for s in cases:
            with self.subTest(snapshot=s):
                self.assertEqual(self.assess(s).status, "unverified")
        self.assertEqual(assess_news(self.now, None, self.b).status, "unverified")

    def test_same_source_or_artifact_rejected(self):
        self.assertEqual(self.assess(b=replace(self.b, source_id=self.a.source_id)).status, "unverified")
        self.assertEqual(self.assess(b=replace(self.b, artifact_sha256=self.a.artifact_sha256)).status, "unverified")

    def test_duplicate_and_malformed_events_rejected(self):
        e = ScheduledEvent("fixture-release", "USD", "high", self.now)
        for events in ((e, e), (replace(e, impact="unknown"),),
                       (replace(e, scheduled_utc=self.now.replace(tzinfo=None)),),
                       (replace(e, currency=[]),)):
            with self.subTest(events=events):
                self.assertEqual(self.assess(replace(self.a, events=events)).status, "unverified")

    def test_reserved_time_and_boundary_window_rejected(self):
        for now in (DEVELOPMENT_END, DEVELOPMENT_END - NEWS_WINDOW,
                    self.now.replace(tzinfo=None)):
            with self.subTest(now=now):
                self.assertEqual(assess_news(now, self.a, self.b).status, "unverified")

    def test_eastern_standard_and_daylight_time(self):
        winter = normalize_local_time(datetime(2018, 1, 12, 8, 30), "America/New_York")
        summer = normalize_local_time(datetime(2018, 7, 13, 8, 30), "America/New_York")
        self.assertEqual(winter, datetime(2018, 1, 12, 13, 30, tzinfo=timezone.utc))
        self.assertEqual(summer, datetime(2018, 7, 13, 12, 30, tzinfo=timezone.utc))

    def test_ambiguous_nonexistent_and_unknown_timezone_rejected(self):
        for stamp in (datetime(2018, 3, 11, 2, 30), datetime(2018, 11, 4, 1, 30)):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                normalize_local_time(stamp, "America/New_York")
        with self.assertRaises(ValueError):
            normalize_local_time(datetime(2018, 1, 12, 8, 30), "invalid/zone")
        with self.assertRaises(ValueError):
            normalize_local_time(self.now, "America/New_York")

    def test_proposal_accepts_only_catalog_identity(self):
        candidate = candidate_id(candidates()[1])
        proposal = review_proposal({"candidate": candidate, "rationale": "Synthetic hypothesis"})
        self.assertEqual(proposal.candidate, candidate)
        self.assertFalse(proposal.trading_authorized)

    def test_proposal_rejects_extra_authority_and_unknown_candidates(self):
        base = {"candidate": candidate_id(candidates()[1]), "rationale": "Hypothesis"}
        for key in ("order", "risk_fraction", "credentials", "threshold", "trading_authorized"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                review_proposal({**base, key: True})
        with self.assertRaises(ValueError):
            review_proposal({**base, "candidate": "unknown"})
        with self.assertRaises(ValueError):
            review_proposal({**base, "rationale": " "})
        with self.assertRaises(ValueError):
            review_proposal({**base, "rationale": "x" * 2001})
