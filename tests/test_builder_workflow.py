import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from builder_workflow import campaign_audience


class CampaignAudienceTests(unittest.TestCase):
    def record(self, buyer=1, **changes):
        row = {"Buyer": SimpleNamespace(id=buyer), "Lead": SimpleNamespace(last_activity=self.now),
               "Source": "Buyer-submitted demo request", "Marketing eligible": True,
               "Status": "New", "Locality": "Whitefield", "Project": "Project A"}
        row.update(changes)
        return row

    def setUp(self):
        self.now = datetime(2026, 11, 17, 12)

    def test_excludes_seeded_unconsented_and_closed_leads(self):
        valid = self.record()
        rows = [valid, self.record(2, Source="Seed sample lead"),
                self.record(3, **{"Marketing eligible": False}),
                self.record(4, Status="Booked"), self.record(5, Status="Closed - lost")]
        self.assertEqual(campaign_audience(rows, now=self.now), [valid])

    def test_audience_deduplicates_buyers_using_newest_matching_enquiry(self):
        older = self.record(Lead=SimpleNamespace(last_activity=self.now - timedelta(days=2)))
        newer = self.record(Source="Channel partner referral")
        self.assertEqual(campaign_audience([older, newer], now=self.now), [newer])

    def test_filters_project_locality_and_recency_before_deduplication(self):
        match = self.record()
        rows = [match, self.record(2, Locality="Hebbal"), self.record(3, Project="Project B"),
                self.record(4, Lead=SimpleNamespace(last_activity=self.now - timedelta(days=31)))]
        self.assertEqual(campaign_audience(rows, "Whitefield", "Project A", days=30, now=self.now), [match])

    def test_withdrawn_consent_removes_buyer_on_next_evaluation(self):
        row = self.record()
        self.assertEqual(len(campaign_audience([row], now=self.now)), 1)
        row["Marketing eligible"] = False
        self.assertEqual(campaign_audience([row], now=self.now), [])
