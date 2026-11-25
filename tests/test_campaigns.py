import json
import unittest
from datetime import datetime, timedelta

import campaign_studio as cs


def campaign(status="Live", launched_seconds_ago=0, days=10):
    now = datetime(2026, 11, 19, 12, 0, 0)
    c = cs.SocialCampaign(id=7, builder_id=1, listing_id=4, project_name="Godrej Woods", goal="Site visits", tone="Premium",
                          platforms_json=json.dumps(["Instagram", "Facebook"]), budget_per_day=5000, days=days,
                          status=status, live_seconds=0, created_at=now - timedelta(hours=1),
                          resumed_at=now - timedelta(seconds=launched_seconds_ago))
    return c, now


class CampaignSimulationTests(unittest.TestCase):
    def test_numbers_only_go_up_and_end_at_the_projection(self):
        c, now = campaign()
        last = -1
        for second in range(0, c.days * cs.DEMO_DAY_SECONDS + 1, 15):
            total = int(cs.live_numbers(c, now + timedelta(seconds=second))["Enquiries"].sum())
            self.assertGreaterEqual(total, last)
            last = total
        self.assertEqual(last, int(cs._totals(c)["Enquiries"].sum()))

    def test_paused_campaigns_stand_still(self):
        c, now = campaign(status="Paused")
        c.live_seconds, c.resumed_at = 120, None
        self.assertEqual(cs._elapsed(c, now), 120)
        self.assertEqual(cs._elapsed(c, now + timedelta(hours=2)), 120)

    def test_enquiries_land_inside_the_run(self):
        c, _ = campaign()
        times = cs._enquiry_times(c)
        self.assertEqual(len(times), int(cs._totals(c)["Enquiries"].sum()))
        self.assertTrue(all(0 <= t <= c.days * cs.DEMO_DAY_SECONDS for t, _ in times))


if __name__ == "__main__":
    unittest.main()
