"""Synthetic point-in-time evidence only; no real calendar or market data."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import hashlib
import unittest

from autotrader.calendar_qualification import (
    COVERAGE,PROTOCOL,SourceReview,assess_reviewed_news,canonical,qualify_snapshot,
)
from autotrader.research_admission import DEVELOPMENT_END

UTC=timezone.utc


def stamp(value):
    return value.isoformat(timespec="seconds").replace("+00:00","Z")


class QualifiedCalendarTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2018,1,12,13,30,tzinfo=UTC)
        self.available=self.now-timedelta(minutes=5)
        self.event={
            "event_id":"usd-payrolls:fixture-1","family":"usd-payrolls","currency":"USD",
            "wall_time":"2018-01-12T08:30:00","source_timezone":"America/New_York",
            "scheduled_utc":stamp(self.now),
        }
        self.first=self.payload("source-a",[self.event.copy()])
        self.second=self.payload("source-b",[self.event.copy()])

    def payload(self,source,events):
        return {"protocol":PROTOCOL,"source_id":source,"available_utc":stamp(self.available),
                "coverage_start_utc":stamp(self.now-timedelta(hours=1)),
                "coverage_end_utc":stamp(self.now+timedelta(hours=1)),
                "covered_families":list(COVERAGE),"events":events}

    def reviewed(self,payload,letter):
        data=canonical(payload)
        d=lambda suffix: hashlib.sha256((letter+suffix).encode()).hexdigest()
        review=SourceReview(payload["source_id"],"publisher-"+letter,"lineage-"+letter,
                            hashlib.sha256(data).hexdigest(),d("original"),d("availability"),
                            d("rights"),d("receipt"),"reviewer",self.available,True,True)
        return data,review

    def pair(self,first=None,second=None,now=None):
        a,ar=self.reviewed(self.first if first is None else first,"a")
        b,br=self.reviewed(self.second if second is None else second,"b")
        return assess_reviewed_news(self.now if now is None else now,a,ar,b,br)

    def test_reviewed_pair_blocks_tracked_event_and_never_authorizes_trading(self):
        result=self.pair()
        self.assertEqual(result.status,"blocked")
        self.assertEqual(result.event_ids,("usd-payrolls:fixture-1",))
        self.assertFalse(result.trading_authorized)

    def test_reviewed_empty_calendar_is_clear_only_for_fixed_catalog(self):
        result=self.pair(self.payload("source-a",[]),self.payload("source-b",[]))
        self.assertEqual(result.status,"clear")
        self.assertFalse(result.trading_authorized)

    def test_event_disagreement_unverified(self):
        self.assertEqual(self.pair(second=self.payload("source-b",[])).status,"unverified")
        other={**self.event,"wall_time":"2018-01-12T08:31:00",
               "scheduled_utc":stamp(self.now+timedelta(minutes=1))}
        self.assertEqual(self.pair(second=self.payload("source-b",[other])).status,"unverified")

    def test_missing_review_wrong_digest_and_unapproved_coverage_or_rights(self):
        a,ar=self.reviewed(self.first,"a")
        b,br=self.reviewed(self.second,"b")
        for review in (None,replace(ar,normalized_sha256="0"*64),
                       replace(ar,coverage_complete=False),replace(ar,rights_approved=False)):
            with self.subTest(review=review):
                self.assertEqual(assess_reviewed_news(self.now,a,review,b,br).status,"unverified")

    def test_shared_publisher_lineage_or_archive_evidence_rejected(self):
        a,ar=self.reviewed(self.first,"a")
        b,br=self.reviewed(self.second,"b")
        for field in ("publisher_id","lineage_id","original_sha256",
                      "historical_availability_sha256","review_receipt_sha256"):
            with self.subTest(field=field):
                result=assess_reviewed_news(self.now,a,ar,b,replace(br,**{field:getattr(ar,field)}))
                self.assertEqual(result.reason,"independent_reviewed_sources_required")

    def test_date_only_availability_and_wrong_availability_attestation(self):
        for value in ("2018-01-12",stamp(self.available-timedelta(seconds=1))):
            payload={**self.first,"available_utc":value}
            self.assertEqual(self.pair(first=payload).status,"unverified")

    def test_future_and_stale_external_availability_rejected(self):
        a,ar=self.reviewed(self.first,"a")
        b,br=self.reviewed(self.second,"b")
        for available in (self.now+timedelta(seconds=1),self.now-timedelta(days=2)):
            self.assertEqual(assess_reviewed_news(self.now,a,replace(ar,verified_available_utc=available),b,br).status,"unverified")

    def test_future_revision_payload_cannot_replace_available_snapshot(self):
        payload={**self.first,"available_utc":stamp(self.now+timedelta(seconds=1))}
        a,ar=self.reviewed(payload,"a")
        b,br=self.reviewed(self.second,"b")
        result=assess_reviewed_news(self.now,a,replace(ar,verified_available_utc=self.now+timedelta(seconds=1)),b,br)
        self.assertEqual(result.status,"unverified")

    def test_wrong_local_clock_date_only_event_and_ambiguous_time_rejected(self):
        for event in ({**self.event,"wall_time":"2018-01-12T09:30:00"},
                      {**self.event,"scheduled_utc":"2018-01-12"},
                      {**self.event,"wall_time":"2018-11-04T01:30:00"}):
            self.assertEqual(self.pair(first=self.payload("source-a",[event])).status,"unverified")

    def test_daylight_saving_conversion_accepts_explicit_correct_fixture(self):
        self.now=datetime(2018,7,13,12,30,tzinfo=UTC)
        self.available=self.now-timedelta(minutes=5)
        event={**self.event,"wall_time":"2018-07-13T08:30:00","scheduled_utc":stamp(self.now)}
        self.assertEqual(self.pair(self.payload("source-a",[event]),self.payload("source-b",[event])).status,"blocked")

    def test_incomplete_event_catalog_window_or_wrong_currency_rejected(self):
        for payload in ({**self.first,"covered_families":list(COVERAGE[:-1])},
                        {**self.first,"coverage_end_utc":stamp(self.now+timedelta(minutes=29))},
                        self.payload("source-a",[{**self.event,"currency":"EUR"}]),
                        self.payload("source-a",[{**self.event,"family":"untracked"}])):
            self.assertEqual(self.pair(first=payload).status,"unverified")

    def test_releases_values_or_provider_selected_impact_are_not_schedule_fields(self):
        for key in ("actual","forecast","previous","revision","impact"):
            self.assertEqual(self.pair(first=self.payload("source-a",[{**self.event,key:"fixture"}])).status,"unverified")

    def test_duplicate_event_or_duplicate_json_field_rejected(self):
        self.assertEqual(self.pair(first=self.payload("source-a",[self.event,self.event])).status,"unverified")
        a,ar=self.reviewed(self.first,"a")
        b,br=self.reviewed(self.second,"b")
        a=a.replace(b'{"available_utc":',b'{"protocol":"duplicate","available_utc":',1)
        ar=replace(ar,normalized_sha256=hashlib.sha256(a).hexdigest())
        self.assertEqual(assess_reviewed_news(self.now,a,ar,b,br).status,"unverified")

    def test_noncanonical_or_tampered_bytes_rejected(self):
        a,ar=self.reviewed(self.first,"a")
        b,br=self.reviewed(self.second,"b")
        for payload,review in ((a+b" ",ar),(a+b" ",replace(ar,normalized_sha256=hashlib.sha256(a+b" ").hexdigest()))):
            self.assertEqual(assess_reviewed_news(self.now,payload,review,b,br).status,"unverified")

    def test_reserved_decision_and_boundary_window_rejected(self):
        for now in (DEVELOPMENT_END,DEVELOPMENT_END-timedelta(minutes=30)):
            self.assertEqual(self.pair(now=now).status,"unverified")

    def test_schedule_timestamp_outside_development_rejected(self):
        # Literal synthetic metadata only, no reserved data reads.
        payload={**self.first,"coverage_end_utc":"2025-01-01T00:00:00Z"}
        self.assertEqual(self.pair(first=payload).status,"unverified")

    def test_normalized_snapshot_binds_exact_reviewed_digest(self):
        data,review=self.reviewed(self.first,"a")
        snapshot=qualify_snapshot(data,review,self.now)
        self.assertEqual(snapshot.artifact_sha256,hashlib.sha256(data).hexdigest())
        self.assertEqual(snapshot.available_utc,self.available)
        self.assertEqual(snapshot.events[0].impact,"high")
