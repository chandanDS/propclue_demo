"""Builder, channel partner and admin endpoints of the React app's API (api/builder.py).

Runs against the local app database (data/propclue_demo.db unless DATABASE_URL is set). Every row
a test creates is removed again in tearDown. Pages that read the PropClue catalogue are skipped
when the catalogue database isn't reachable.
"""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch
from datetime import date, datetime, timedelta

os.environ.setdefault("PROPCLUE_DEMO_PASSWORD", "")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402

import auth  # noqa: E402
import database  # noqa: E402
import enquiries as enq  # noqa: E402
from api.builder_common import catalog  # noqa: E402
from api.deps import COOKIE, ensure_tables  # noqa: E402
from api.main import app  # noqa: E402
from api.models import ListingPublication, ListingRevision, PortfolioListingOwner, BuilderCampaignOwner, ListingBuyerControls  # noqa: E402
from campaign_studio import SocialCampaign  # noqa: E402
from database import (AuditLog, Builder, Campaign, ChannelPartnerProfile, ConsentRecord, Lead, LeadActivity,  # noqa: E402
                      Project, ProjectInventory, User)
from portfolio_editor import PortfolioListing  # noqa: E402

HEADERS = {"X-PropClue": "1"}
TEST_TAG = "apitest.builder"


class BuilderApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mode = patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"})
        mode.start()
        cls.addClassCleanup(mode.stop)
        ensure_tables()
        cls.catalog_ok = catalog()[2]

    def setUp(self):
        self.session = database.SessionLocal()
        self.users: list[int] = []
        self.enquiries: list[int] = []
        self.listings: list[int] = []
        self.campaigns: list[int] = []
        self.previews: list[int] = []
        self.restore: list = []
        self.started = datetime.utcnow() - timedelta(seconds=1)

    def tearDown(self):
        s = self.session
        s.rollback()
        for fn in self.restore:
            fn(s)
        if self.enquiries:
            s.execute(delete(enq.EnquiryEvent).where(enq.EnquiryEvent.enquiry_id.in_(self.enquiries)))
            s.execute(delete(enq.CatalogEnquiry).where(enq.CatalogEnquiry.id.in_(self.enquiries)))
        if self.listings:
            s.execute(delete(ListingBuyerControls).where(ListingBuyerControls.public_id.in_([-i for i in self.listings])))
            s.execute(delete(PortfolioListingOwner).where(PortfolioListingOwner.listing_id.in_(self.listings)))
            s.execute(delete(ListingPublication).where(ListingPublication.listing_id.in_(self.listings)))
            s.execute(delete(ListingRevision).where(ListingRevision.listing_id.in_(self.listings)))
            s.execute(delete(PortfolioListing).where(PortfolioListing.id.in_(self.listings)))
        if self.campaigns:
            s.execute(delete(SocialCampaign).where(SocialCampaign.id.in_(self.campaigns)))
        if self.previews:
            s.execute(delete(BuilderCampaignOwner).where(BuilderCampaignOwner.campaign_id.in_(self.previews)))
            s.execute(delete(Campaign).where(Campaign.id.in_(self.previews)))
        # Notifications and audit rows written during the test by the accounts it used.
        actors = self.users + [self.builder_user().id, self.aster_user().id, self.admin_user().id]
        s.execute(delete(enq.Notification).where(enq.Notification.created_at >= self.started,
                                                 enq.Notification.title.like("%apitest%") | enq.Notification.body.like("%apitest%")
                                                 | enq.Notification.user_id.in_(actors)))
        s.execute(delete(AuditLog).where(AuditLog.created_at >= self.started, AuditLog.actor_id.in_(actors)))
        if self.users:
            leads = s.scalars(select(Lead.id).where(Lead.buyer_id.in_(self.users))).all()
            s.execute(delete(LeadActivity).where(LeadActivity.lead_id.in_(leads) | LeadActivity.actor_id.in_(self.users)))
            s.execute(delete(Lead).where(Lead.id.in_(leads)))
            s.execute(delete(ConsentRecord).where(ConsentRecord.user_id.in_(self.users)))
            s.execute(delete(ChannelPartnerProfile).where(ChannelPartnerProfile.user_id.in_(self.users)))
            s.execute(delete(enq.Notification).where(enq.Notification.user_id.in_(self.users)))
            s.execute(delete(auth.UserSession).where(auth.UserSession.user_id.in_(self.users)))
            s.execute(delete(User).where(User.id.in_(self.users)))
        s.execute(delete(auth.UserSession).where(auth.UserSession.user_agent == "builder api test"))
        s.commit()
        s.close()

    # ---------- helpers ----------

    def by_email(self, email: str) -> User:
        return self.session.scalar(select(User).where(User.email == email))

    def builder_user(self) -> User:
        return self.by_email(enq.DEMO_BUILDER_EMAIL)

    def aster_user(self) -> User:
        return self.by_email("demo.builder@propclue.test")

    def admin_user(self) -> User:
        return self.by_email("demo.admin@propclue.test")

    def client_for(self, user: User) -> TestClient:
        token = auth.start_session(self.session, user, "builder api test")
        client = TestClient(app)
        client.cookies.set(COOKIE, token)
        return client

    def make_user(self, role: str, suffix: str, **extra) -> User:
        user = User(role=role, name=f"Apitest {suffix}", email=f"{TEST_TAG}.{suffix}@gmail.com", **extra)
        self.session.add(user)
        self.session.commit()
        self.users.append(user.id)
        return user

    def make_enquiry(self, kind: str = "enquiry") -> enq.CatalogEnquiry:
        buyer = self.make_user("buyer", f"buyer{len(self.users)}")
        builder = self.session.get(Builder, self.builder_user().builder_id)
        listing = {"id": 999001, "project_name": "Apitest Residency", "builder_name": builder.name, "Locality": "Hebbal"}
        item = enq.submit(self.session, buyer, listing, kind, name="Apitest Buyer", phone="9876543210",
                          email=buyer.email, visit_date=date.today() + timedelta(days=3), visit_slot=enq.SLOTS[0])
        self.enquiries.append(item.id)
        return item

    # ---------- access ----------

    def test_signed_out_and_wrong_role_are_refused(self):
        self.assertEqual(TestClient(app).get("/api/builder/enquiries").status_code, 401)
        buyer = self.client_for(self.make_user("buyer", "role"))
        response = buyer.get("/api/builder/leads")
        self.assertEqual(response.status_code, 403)
        self.assertIn("error", response.json())
        self.assertEqual(buyer.get("/api/admin/platform").status_code, 403)
        self.assertEqual(buyer.get("/api/partner").status_code, 403)

    def test_changes_need_the_propclue_header(self):
        client = self.client_for(self.builder_user())
        self.assertEqual(client.post("/api/builder/enquiries/sample").status_code, 403)

    # ---------- enquiries ----------

    def test_enquiry_moves_along_and_tells_the_buyer(self):
        item = self.make_enquiry("enquiry")
        client = self.client_for(self.builder_user())
        board = client.get("/api/builder/enquiries").json()
        mine = next(i for i in board["items"] if i["id"] == item.id)
        self.assertEqual(mine["column"], "New")
        self.assertEqual(mine["next"]["action"], "Mark as contacted")
        self.assertIn("docket_items", board["options"])

        moved = client.post(f"/api/builder/enquiries/{item.id}/advance", json={}, headers=HEADERS).json()
        self.assertEqual(moved["item"]["status"], "Contacted")
        self.assertTrue(moved["told"])
        client.post(f"/api/builder/enquiries/{item.id}/advance", json={}, headers=HEADERS)
        day = (date.today() + timedelta(days=4)).isoformat()
        booked = client.post(f"/api/builder/enquiries/{item.id}/advance", json={"visit_date": day, "visit_slot": enq.SLOTS[2]},
                             headers=HEADERS).json()["item"]
        self.assertEqual(booked["status"], "Confirmed")
        self.assertEqual(booked["visit_date"], day)

        past = client.post(f"/api/builder/enquiries/{item.id}/advance", json={"visit_date": date.today().isoformat()}, headers=HEADERS)
        self.assertEqual(past.status_code, 400)

        # No partner actions or outbound messages without the buyer's explicit care consent.
        import uuid
        for action in ("cab", "docket", "reminder", "location", "loan"):
            response = client.post(f"/api/builder/enquiries/{item.id}/care", json={"action": action,
                "idempotency_key": str(uuid.uuid4())}, headers=HEADERS)
            self.assertEqual(response.status_code, 403, response.text)
            self.assertNotIn("trip", response.json())
        closed = client.post(f"/api/builder/enquiries/{item.id}/close", json={"reason": "Bought elsewhere"}, headers=HEADERS).json()
        self.assertEqual(closed["item"]["status_label"], "Lost")
        self.assertGreaterEqual(len(closed["item"]["events"]), 5)
        told = self.session.scalars(select(enq.Notification).where(enq.Notification.user_id == item.buyer_id)).all()
        self.assertGreaterEqual(len(told), 8)

    def test_other_builders_cannot_touch_a_request(self):
        item = self.make_enquiry()
        client = self.client_for(self.aster_user())
        r = client.post(f"/api/builder/enquiries/{item.id}/advance", json={}, headers=HEADERS)
        self.assertEqual(r.status_code, 404)

    def test_bad_close_reason_and_unknown_care_action(self):
        item = self.make_enquiry()
        client = self.client_for(self.builder_user())
        self.assertEqual(client.post(f"/api/builder/enquiries/{item.id}/close", json={"reason": "Because"}, headers=HEADERS).status_code, 400)
        self.assertEqual(client.post(f"/api/builder/enquiries/{item.id}/care", json={"action": "sms"}, headers=HEADERS).status_code, 422)

    def test_admin_without_a_builder_gets_a_plain_message(self):
        r = self.client_for(self.admin_user()).get("/api/builder/enquiries")
        self.assertEqual(r.status_code, 400)
        self.assertIn("isn't linked", r.json()["error"])

    # ---------- portfolio and listings ----------

    def test_portfolio_labels_sample_figures(self):
        body = self.client_for(self.aster_user()).get("/api/builder/portfolio").json()
        self.assertIn("sample", body)
        self.assertIn("weeks", body["sample"])
        self.assertEqual(len(body["sample"]["weeks"]), 13)
        self.assertTrue(body["projects"])

    def test_listing_create_edit_and_live_switch(self):
        client = self.client_for(self.builder_user())
        made = client.post("/api/builder/listings", json={"status": "Inactive", "data": {
            "name": "Apitest Towers", "locality": "Hebbal", "stage": "New launch", "units": [{"Configuration": "2 BHK"}],
            "photos": ["sneaky.jpg"]}}, headers=HEADERS)
        self.assertEqual(made.status_code, 200, made.text)
        listing = made.json()
        self.listings.append(listing["id"])
        self.assertEqual(listing["data"]["photos"], [])  # files aren't stored
        saved = client.put(f"/api/builder/listings/{listing['id']}", json={"status": "Draft", "data": {**listing["data"], "rera": "PRM/KA/1"}},
                           headers=HEADERS).json()
        self.assertEqual(saved["status"], "Draft")
        self.assertEqual(saved["data"]["rera"], "PRM/KA/1")
        self.assertFalse(saved["review"]["live"])
        self.assertEqual(client.patch(f"/api/builder/listings/{listing['id']}/live", json={"live": True}, headers=HEADERS).status_code, 400)
        off = client.patch(f"/api/builder/listings/{listing['id']}/live", json={"live": False}, headers=HEADERS).json()
        self.assertEqual(off["status"], "Inactive")
        nameless = client.post("/api/builder/listings", json={"data": {"name": "  "}}, headers=HEADERS)
        self.assertEqual(nameless.status_code, 400)
        other = self.client_for(self.aster_user()).patch(f"/api/builder/listings/{listing['id']}/live", json={"live": True}, headers=HEADERS)
        self.assertEqual(other.status_code, 404)

    # ---------- campaigns ----------

    def test_campaign_draft_launch_pause_resume_end(self):
        if not self.catalog_ok:
            self.skipTest("The PropClue catalogue isn't reachable.")
        client = self.client_for(self.builder_user())
        board = client.get("/api/builder/campaigns").json()
        self.assertTrue(board["projects"])
        setup = {"listing_id": board["projects"][0]["id"], "platforms": ["Instagram", "X"], "goal": "Enquiries", "tone": "Premium"}
        draft = client.post("/api/builder/campaigns/draft", json=setup, headers=HEADERS).json()
        self.assertLessEqual(len(draft["posts"]["X"]), 280)
        made = client.post("/api/builder/campaigns", json={**setup, "budget_per_day": 2000, "days": 5, "posts": draft["posts"]},
                           headers=HEADERS).json()
        self.campaigns.append(made["id"])
        self.assertEqual(made["status"], "Draft")
        for action, status in (("launch", "Live"), ("pause", "Paused"), ("resume", "Live"), ("end", "Completed")):
            r = client.post(f"/api/builder/campaigns/{made['id']}/{action}", headers=HEADERS)
            self.assertEqual(r.json()["status"], status, r.text)
        self.assertEqual(client.post(f"/api/builder/campaigns/{made['id']}/pause", headers=HEADERS).status_code, 400)
        bad = client.post("/api/builder/campaigns/draft", json={**setup, "platforms": ["MySpace"]}, headers=HEADERS)
        self.assertEqual(bad.status_code, 400)

    # ---------- leads, inventory, previews ----------

    def test_lead_update_writes_history_and_audit(self):
        aster = self.aster_user()
        lead = self.session.scalar(select(Lead).where(Lead.builder_id == aster.builder_id).limit(1))
        before = (lead.status, lead.assigned_to, lead.last_activity)
        self.restore.append(lambda s, lid=lead.id, b=before: _restore_lead(s, lid, b))
        client = self.client_for(aster)
        buyer = self.session.get(User, lead.buyer_id)
        body = client.get(f"/api/builder/leads?city={buyer.city}").json()
        self.assertTrue(any(r["id"] == lead.id for r in body["items"]))
        r = client.post(f"/api/builder/leads/{lead.id}", json={"status": "Qualified", "owner": "Apitest", "action": "Qualified",
                                                              "note": "apitest", "due_at": "2026-12-01T17:00:00"}, headers=HEADERS)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "Qualified")
        self.assertEqual(r.json()["history"][-1]["note"], "apitest")
        self.assertEqual(client.post(f"/api/builder/leads/{lead.id}", json={"status": "Sold", "action": "Qualified"},
                                     headers=HEADERS).status_code, 400)
        csv_text = client.get(f"/api/builder/leads.csv?city={buyer.city}").text
        self.assertTrue(csv_text.startswith("Buyer name,City,Locality"))

    def test_inventory_update_is_marked_unverified(self):
        aster = self.aster_user()
        client = self.client_for(aster)
        body = client.get("/api/builder/inventory").json()
        unit = next(u for p in body["projects"] for u in p["units"])
        row = self.session.get(ProjectInventory, unit["id"])
        before = (row.availability, row.source_name, row.verification_status, row.updated_at)
        self.restore.append(lambda s, uid=row.id, b=before: _restore_unit(s, uid, b))
        r = client.post(f"/api/builder/inventory/{unit['id']}", json={"availability": "Sold"}, headers=HEADERS).json()
        self.assertEqual(r["availability"], "Sold")
        self.assertIn("not externally verified", r["verification"])

    def test_campaign_preview_needs_consent_and_sends_nothing(self):
        aster = self.aster_user()
        client = self.client_for(aster)
        project = self.session.scalar(select(Project).where(Project.builder_id == aster.builder_id).limit(1))
        buyer = self.make_user("buyer", "consent", city=project.city, locality="Apitest Nagar")
        self.session.add(ConsentRecord(user_id=buyer.id, purpose="builder_marketing", granted=True, source="apitest"))
        lead = Lead(builder_id=aster.builder_id, buyer_id=buyer.id, project_id=project.id, status="New", last_activity=datetime.utcnow())
        self.session.add(lead)
        self.session.flush()
        self.session.add(LeadActivity(lead_id=lead.id, action="Buyer enquiry submitted", status_after="New"))
        self.session.commit()
        audience = client.get(f"/api/builder/audience?city={project.city}&locality=Apitest+Nagar").json()
        self.assertEqual(audience["eligible"], 1)
        r = client.post("/api/builder/campaign-preview", json={"city": project.city, "name": "Apitest preview", "channel": "SMS",
                                                               "locality": "Apitest Nagar"}, headers=HEADERS).json()
        self.previews.append(r["id"])
        self.assertEqual(r["eligible"], 1)
        self.assertEqual(self.session.get(Campaign, r["id"]).status, "Simulated")
        none = client.post("/api/builder/campaign-preview", json={"city": project.city, "channel": "SMS", "locality": "Nowhere"},
                           headers=HEADERS)
        self.assertEqual(none.status_code, 400)

    def test_demand_defaults_to_protected_measured_data(self):
        if not self.catalog_ok:
            self.skipTest("The PropClue catalogue isn't reachable.")
        body = self.client_for(self.builder_user()).get("/api/builder/demand").json()
        self.assertEqual(body["source"], "measured")
        self.assertGreaterEqual(body["minimum_buyers"], 5)
        self.assertTrue(all(a["counts"]["interest"]["min"] >= body["minimum_buyers"] for a in body["areas"]))

    # ---------- channel partner ----------

    def test_partner_is_locked_until_approved_then_refers(self):
        aster = self.aster_user()
        partner = self.make_user("channel_partner", "partner")
        profile = ChannelPartnerProfile(user_id=partner.id, company_name="Apitest Realty", builder_id=aster.builder_id,
                                        status="Pending approval")
        self.session.add(profile)
        self.session.commit()
        client = self.client_for(partner)
        self.assertFalse(client.get("/api/partner").json()["approved"])
        self.assertEqual(client.post("/api/partner/referrals", json={"project_id": 1, "buyer_name": "x", "buyer_email": "x@y.co",
                                                                    "consent": True}, headers=HEADERS).status_code, 403)
        profile.status = "Approved · demo"
        self.session.commit()
        workspace = client.get("/api/partner").json()
        self.assertTrue(workspace["approved"])
        project_id = workspace["projects"][0]["id"]
        no_consent = client.post("/api/partner/referrals", json={"project_id": project_id, "buyer_name": "Apitest Ref",
                                                                "buyer_email": f"{TEST_TAG}.ref@gmail.com"}, headers=HEADERS)
        self.assertEqual(no_consent.status_code, 400)
        sent = client.post("/api/partner/referrals", json={"project_id": project_id, "buyer_name": "Apitest Ref",
                                                          "buyer_email": f"{TEST_TAG}.ref@gmail.com", "consent": True,
                                                          "visit_at": "2026-12-02T11:00:00"}, headers=HEADERS)
        self.assertEqual(sent.status_code, 200, sent.text)
        self.users.append(self.by_email(f"{TEST_TAG}.ref@gmail.com").id)
        self.assertTrue(sent.json()["ref"].startswith("PC-"))
        self.assertEqual(len(sent.json()["referrals"]), 1)
        clash = client.post("/api/partner/referrals", json={"project_id": project_id, "buyer_name": "Admin",
                                                           "buyer_email": "demo.admin@propclue.test", "consent": True}, headers=HEADERS)
        self.assertEqual(clash.status_code, 400)

    # ---------- admin ----------

    def test_admin_platform_and_data(self):
        client = self.client_for(self.admin_user())
        platform = client.get("/api/admin/platform").json()
        self.assertGreater(platform["counts"]["buyers"], 0)
        self.assertEqual(platform["reset_word"], "RESET")
        sources = client.get("/api/admin/data-sources").json()
        self.assertEqual(sources["tracked"], len(sources["items"]))
        for source in sources["connected"]:  # outside sources only, never PropClue's own data
            self.assertFalse(source["licence"].startswith("Ours"))
            self.assertGreater(source["facts"], 0)
        self.assertIn("available", client.get("/api/admin/pipelines").json())

    def test_site_insights_compare_two_areas_with_labels_and_gaps(self):
        if not self.catalog_ok:
            self.skipTest("catalogue not available")
        client = self.client_for(self.builder_user())
        body = client.get("/api/builder/site-insights", params={"market": "bangalore", "size": "3 BHK",
                                                                "budget": "₹1.5 Cr to ₹3 Cr"}).json()
        self.assertEqual((body["size"], body["budget"]), ("3 BHK", "₹1.5 Cr to ₹3 Cr"))
        self.assertGreaterEqual(len(body["compare"]), 1)
        for area in body["compare"]:
            d = area["demand"]
            self.assertEqual(d["matching"], d["real"] + d["sample"])  # real and sample always apart
            self.assertAlmostEqual(area["gap"], round(d["matching"] / (area["supply_matching"] + 1), 2))
            self.assertEqual({p["key"] for p in area["prices"]}, {"price_psf", "rental_yield", "price_trend_6m"})
            self.assertEqual(len(area["not_available"]), 3)  # parcels, guidance value, sale prices
            self.assertIn("counts", area["surroundings"])
            for project in area["supply"]["projects"]:
                self.assertEqual(project["sizes_method"], "sample")
        gaps = [a["gap"] for a in body["shortlist"]]
        self.assertEqual(gaps, sorted(gaps, reverse=True))
        picked = [a["slug"] for a in body["areas"][:2]]
        chosen = client.get("/api/builder/site-insights", params={"market": "bangalore", "areas": ",".join(picked)}).json()
        self.assertEqual([a["slug"] for a in chosen["compare"]], picked)

    def test_site_insights_are_for_builders(self):
        buyer = self.make_user("buyer", "site-insights")
        self.assertEqual(self.client_for(buyer).get("/api/builder/site-insights").status_code, 403)

    def test_reset_needs_the_typed_word_and_an_admin(self):
        self.assertEqual(self.client_for(self.admin_user()).post("/api/admin/reset-demo", json={"confirm": "reset please"},
                                                                 headers=HEADERS).status_code, 400)
        self.assertEqual(self.client_for(self.builder_user()).post("/api/admin/reset-demo", json={"confirm": "RESET"},
                                                                   headers=HEADERS).status_code, 403)

    def test_markets(self):
        if not self.catalog_ok:
            self.skipTest("The PropClue catalogue isn't reachable.")
        body = self.client_for(self.admin_user()).get("/api/admin/markets").json()
        self.assertTrue(body["markets"])
        self.assertIn("supply", body)


def _restore_lead(session, lead_id, before):
    lead = session.get(Lead, lead_id)
    lead.status, lead.assigned_to, lead.last_activity = before
    session.execute(delete(LeadActivity).where(LeadActivity.lead_id == lead_id, LeadActivity.note == "apitest"))
    session.commit()


def _restore_unit(session, unit_id, before):
    row = session.get(ProjectInventory, unit_id)
    row.availability, row.source_name, row.verification_status, row.updated_at = before
    session.commit()


if __name__ == "__main__":
    unittest.main()
