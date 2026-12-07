"""Account isolation, explicit claims and demo-only fallback. Uses an isolated SQLite DB."""
import unittest
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient
from sqlalchemy import select

import auth
import enquiries
from database import Lead, LeadActivity, Locality, Project, ProjectInventory, User, ConsentRecord
from api import buyer_data
from api.deps import COOKIE
from api.main import app
from api.models import BuilderProjectAssignment, BuilderProjectClaim, ListingRevision
from tests import test_listing_review as review_tests

HEADERS = review_tests.HEADERS


class ProjectClaimTests(unittest.TestCase):
    def setUp(self):
        self.fixture = review_tests.ListingReviewTests()
        self.fixture.setUp()
        self.builder, self.staff, self.buyer, self.other = self.fixture.clients
        self.factory = self.fixture.factory
        areas, base, photos, points, contexts = buyer_data._source_catalogue()
        frame = pd.concat([base, base.assign(id=56, project_name="Same project label", builder_name="Review Builder Ltd."),
                           base.assign(id=57, project_name="Shared company project")], ignore_index=True)
        self.frame = frame
        self.patches = [patch("api.project_claims.catalog", return_value=(areas, frame, True)),
                        patch("api.builder_common.catalog", return_value=(areas, frame, True)),
                        patch("api.builder_work.catalog", return_value=(areas, frame, True)),
                        patch.object(buyer_data, "_source_catalogue", return_value=(areas, frame, photos, points, contexts))]
        for p in self.patches: p.start()
        with self.factory() as session:
            sibling = User(role="builder", builder_id=1, name="Legacy colleague", email="colleague@review.test")
            session.add(sibling); session.commit()
            self.sibling_id = sibling.id
            self.sibling = TestClient(app)
            self.sibling.cookies.set(COOKIE, auth.start_session(session, sibling, "claim test"))
            for lid in (55, 56, 57):
                enquiries.submit(session, session.get(User, 3), {"id": lid, "project_name": "Same project label",
                    "builder_name": "Review Builder Ltd.", "Locality": "Hebbal"}, "enquiry", name=f"Buyer for project {lid}",
                    phone="9876543210", email=f"buyer{lid}@gmail.com", message=f"Private request for {lid}")

    def tearDown(self):
        self.sibling.close()
        for p in reversed(self.patches): p.stop()
        self.fixture.tearDown()

    def claim(self, listing=55, client=None):
        response = (client or self.builder).post("/api/builder/project-claims", json={"catalogue_id": listing,
            "evidence": "I am the authorised project sales contact. Staff can confirm with our business office."}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def decide(self, claim, decision="approved", note="", workspace=None):
        return self.staff.post(f"/api/admin/project-claims/{claim['id']}/decision", json={"decision": decision,
            "version": claim["version"], "note": note, "workflow_project_id": workspace}, headers=HEADERS)

    def workspace(self, name, builder_id=1):
        with self.factory() as session:
            area = Locality(name="Hebbal", city="Bengaluru", latitude=13, longitude=77, base_rate=0,
                            locality_score=0, rental_yield=0, flood_score=0)
            session.add(area); session.flush()
            project = Project(builder_id=builder_id, locality_id=area.id, name=name, city="Bengaluru", configuration="2 BHK",
                area_sqft=900, asking_price=8_000_000, transaction_price=8_000_000, monthly_rent=0, latitude=13,
                longitude=77, launch_year=2026, possession="2028", status="Under construction")
            session.add(project); session.flush()
            lead = Lead(builder_id=builder_id, project_id=project.id, buyer_id=3)
            session.add(lead); session.flush()
            session.add(LeadActivity(lead_id=lead.id, actor_id=3, action="Buyer enquiry submitted"))
            session.add(ConsentRecord(user_id=3, purpose="builder_marketing", granted=True))
            unit = ProjectInventory(project_id=project.id, unit_label=f"{name}-101", asking_price=8_000_000)
            session.add(unit); session.commit()
            return project.id, lead.id, unit.id

    def test_no_name_match_or_stand_in_grants_access_and_pending_is_private(self):
        board = self.builder.get("/api/builder/enquiries").json()
        self.assertEqual(board["items"], [])
        self.assertFalse(board["demo_mode"])
        self.assertIsNone(board["stand_in_note"])
        self.assertEqual(self.builder.get("/api/builder/listings").json()["items"], [])
        claim = self.claim()
        self.assertEqual(self.builder.get("/api/builder/enquiries").json()["items"], [])
        confirmed = self.decide(claim)
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        board = self.builder.get("/api/builder/enquiries").json()
        self.assertEqual([r["contact_name"] for r in board["items"]], ["Buyer for project 55"])
        self.assertEqual([r["listing_id"] for r in self.builder.get("/api/builder/listings").json()["items"]], [55])
        self.assertEqual(self.other.get("/api/builder/enquiries").json()["items"], [])
        self.assertEqual(self.builder.post("/api/builder/enquiries/sample", headers=HEADERS).status_code, 403)

    def test_other_accounts_in_same_legacy_company_do_not_inherit_claim(self):
        self.assertEqual(self.decide(self.claim()).status_code, 200)
        own = self.builder.get("/api/builder/enquiries").json()["items"][0]
        self.assertEqual(self.sibling.get("/api/builder/enquiries").json()["items"], [])
        self.assertEqual(self.sibling.get("/api/builder/project-claims").json()["items"], [])
        self.assertEqual(self.sibling.get("/api/builder/listings").json()["items"], [])
        self.assertEqual(self.sibling.post(f"/api/builder/enquiries/{own['id']}/advance", json={}, headers=HEADERS).status_code, 404)
        catalogue = self.sibling.get("/api/builder/project-catalogue").json()["items"]
        self.assertEqual(next(r for r in catalogue if r["id"] == 55)["ownership"], "assigned")
        self.assertEqual(self.decide(self.claim(57, self.sibling)).status_code, 200)
        self.assertEqual([r["contact_name"] for r in self.sibling.get("/api/builder/enquiries").json()["items"]], ["Buyer for project 57"])

    def test_leads_exports_inventory_and_mutations_require_explicit_workspace_link(self):
        project, lead, unit = self.workspace("Confirmed workspace")
        _, hidden_lead, hidden_unit = self.workspace("Unconfirmed workspace")
        claim = self.claim()
        self.assertEqual(self.builder.get("/api/builder/leads").json()["items"], [])
        self.assertEqual(self.decide(claim, workspace=project).status_code, 200)
        items = self.builder.get("/api/builder/leads").json()["items"]
        self.assertEqual([r["id"] for r in items if not r.get("request_id")], [lead])
        self.assertEqual([r["buyer_name"] for r in items if r.get("request_id")], ["Buyer for project 55"])
        self.assertEqual(self.sibling.get("/api/builder/leads").json()["items"], [])
        self.assertEqual(self.other.get("/api/builder/leads?builder_id=1").json()["items"], [])
        csv = self.builder.get("/api/builder/leads.csv").text
        self.assertIn("Confirmed workspace", csv)
        self.assertNotIn("Unconfirmed workspace", csv)
        self.assertEqual([p["id"] for p in self.builder.get("/api/builder/inventory").json()["projects"]], [project])
        self.assertEqual(self.builder.post(f"/api/builder/inventory/{hidden_unit}", json={"availability": "Sold"}, headers=HEADERS).status_code, 404)
        self.assertEqual(self.builder.post(f"/api/builder/inventory/{unit}", json={"availability": "Sold"}, headers=HEADERS).status_code, 200)
        body = {"status": "Contacted", "action": "Contacted"}
        self.assertEqual(self.builder.post(f"/api/builder/leads/{hidden_lead}", json=body, headers=HEADERS).status_code, 404)
        self.assertEqual(self.sibling.post(f"/api/builder/leads/{lead}", json=body, headers=HEADERS).status_code, 404)
        self.assertEqual(self.builder.post(f"/api/builder/leads/{lead}", json=body, headers=HEADERS).status_code, 200)
        self.assertEqual([p["id"] for p in self.builder.get("/api/builder/portfolio").json()["projects"]], [project])

    def test_competing_claims_conflict_and_revocation_removes_access_immediately(self):
        first, competing = self.claim(), self.claim(client=self.other)
        confirmed = self.decide(first)
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(self.decide(competing).status_code, 409)
        item = self.builder.get("/api/builder/listings").json()["items"][0]
        enquiry = self.builder.get("/api/builder/enquiries").json()["items"][0]
        revoke = self.staff.post(f"/api/admin/project-claims/{first['id']}/revoke", json={"version": confirmed.json()["version"], "note": "Incorrect company confirmed."}, headers=HEADERS)
        self.assertEqual(revoke.status_code, 200, revoke.text)
        self.assertEqual(self.builder.get("/api/builder/enquiries").json()["items"], [])
        self.assertEqual(self.builder.get("/api/builder/listings").json()["items"], [])
        self.assertEqual(self.builder.post(f"/api/builder/listings/{item['id']}/submit", headers=HEADERS).status_code, 404)
        self.assertEqual(self.builder.post(f"/api/builder/enquiries/{enquiry['id']}/advance", json={}, headers=HEADERS).status_code, 404)
        self.assertEqual(self.decide(competing).status_code, 200)
        self.assertEqual(len(self.other.get("/api/builder/enquiries").json()["items"]), 1)

    def test_rejection_resubmission_and_stale_decisions(self):
        claim = self.claim()
        self.assertEqual(self.decide(claim, "rejected").status_code, 400)
        self.assertEqual(self.decide(claim, "rejected", "Provide a company authorisation reference.").status_code, 200)
        self.assertEqual(self.builder.get("/api/builder/project-claims").json()["items"][0]["note"], "Provide a company authorisation reference.")
        replacement = self.claim()
        self.assertGreater(replacement["version"], claim["version"])
        self.assertEqual(self.decide(claim).status_code, 409)
        self.assertEqual(self.decide(replacement).status_code, 200)

    def test_claim_validation_staff_only_and_no_cross_builder_workspace_link(self):
        claim = self.claim()
        path = f"/api/admin/project-claims/{claim['id']}/decision"
        for client in (self.builder, self.other, self.buyer, self.sibling):
            self.assertEqual(client.get("/api/admin/project-claims").status_code, 403)
            self.assertEqual(client.post(path, json={"decision": "approved", "version": 1}, headers=HEADERS).status_code, 403)
        self.assertEqual(self.buyer.post("/api/builder/project-claims", json={"catalogue_id": 55, "evidence": "x"}, headers=HEADERS).status_code, 403)
        self.assertEqual(self.builder.post("/api/builder/project-claims", json={"catalogue_id": 9999, "evidence": "x"}, headers=HEADERS).status_code, 404)
        foreign_project, _, _ = self.workspace("Other company workspace", builder_id=2)
        self.assertEqual(self.decide(claim, workspace=foreign_project).status_code, 400)
        self.assertEqual(self.staff.post(path, json={"decision": "approved", "version": 1}).status_code, 403)

    def test_new_signups_cannot_join_an_existing_builder_workspace(self):
        body = {"role": "Builder", "name": "New builder", "email": "claims.newbuilder@gmail.com", "password": "ClaimTest2026!", "builder_id": 1,
                "builder_company": "Review Builder"}
        response = self.buyer.post("/api/auth/signup", json=body, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["user"]["role"], "builder")
        self.assertNotIn(response.json()["user"]["builder"]["id"], (1, 2))
        self.assertEqual(self.buyer.get("/api/builder/enquiries").json()["items"], [])
        self.assertEqual(self.buyer.get("/api/builder/leads").json()["items"], [])

    def test_stand_ins_only_in_explicit_demo_mode(self):
        with self.factory() as session:
            builder = session.get(User, 4).builder_id
            from database import Builder
            company = session.get(Builder, builder)
            own, stand_in = enquiries.own_listings(self.frame, company)
            self.assertTrue(own.empty)
            self.assertFalse(stand_in)
            with patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1"}):
                own, stand_in = enquiries.own_listings(self.frame, company)
                self.assertFalse(own.empty)
                self.assertTrue(stand_in)

    def test_transfer_preserves_public_approval_without_exposing_private_drafts(self):
        claim = self.claim()
        confirmed = self.decide(claim).json()
        listing = self.builder.get("/api/builder/listings").json()["items"][0]
        data = {**self.fixture.data, "name": "Last approved project", "documents": {"RERA certificate": self.fixture.upload()}}
        sent = self.builder.put(f"/api/builder/listings/{listing['id']}", json={"status": "Active", "data": data}, headers=HEADERS)
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertEqual(self.fixture.decision(sent.json()["review"]["revision_id"]).status_code, 200)
        self.builder.put(f"/api/builder/listings/{listing['id']}", json={"status": "Draft", "data": {**data, "name": "Private unapproved draft"}}, headers=HEADERS)
        self.assertEqual(self.staff.post(f"/api/admin/project-claims/{claim['id']}/revoke", json={"version": confirmed["version"], "note": "New responsible account."}, headers=HEADERS).status_code, 200)
        next_claim = self.claim(55, self.sibling)
        self.assertEqual(self.decide(next_claim).status_code, 200)
        fresh = self.sibling.get("/api/builder/listings").json()["items"]
        self.assertEqual(len(fresh), 1)
        self.assertNotEqual(fresh[0]["id"], listing["id"])
        self.assertNotEqual(fresh[0]["name"], "Private unapproved draft")
        self.assertEqual(self.sibling.put(f"/api/builder/listings/{listing['id']}", json={"data": self.fixture.data}, headers=HEADERS).status_code, 404)
        self.assertEqual(self.buyer.get("/api/listings/55").json()["name"], "Last approved project")
        self.assertEqual(self.sibling.patch(f"/api/builder/listings/{fresh[0]['id']}/live", json={"live": False}, headers=HEADERS).status_code, 200)
        self.assertEqual(self.buyer.get("/api/listings/55").status_code, 404)


if __name__ == "__main__":
    unittest.main()
