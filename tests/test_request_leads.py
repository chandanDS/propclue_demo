"""Buyer requests for builder-created projects must reach Leads without a legacy Project row."""
import unittest
from datetime import date, timedelta
from sqlalchemy import select

import enquiries
from database import User
from api.models import PortfolioListingOwner
from api.deps import COOKIE
from fastapi.testclient import TestClient
import auth
from tests import test_listing_review as fixtures


class RequestLeadTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ListingReviewTests(); self.fixture.setUp()
        self.builder, self.admin, self.buyer, self.other = self.fixture.clients
        self.item = self.fixture.create()
        self.assertEqual(self.fixture.decision(self.item["review"]["revision_id"]).status_code, 200)
        self.lid = -self.item["id"]

    def tearDown(self):
        self.fixture.tearDown()

    def visit(self):
        response = self.buyer.post(f"/api/listings/{self.lid}/requests", headers=fixtures.HEADERS, json={
            "kind": "visit", "name": "Test Visitor", "phone": "9876543210", "email": "visitor@propclue-qa.in",
            "visit_date": str(date.today()+timedelta(days=2)), "visit_slot": enquiries.SLOTS[0], "consent": True})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["request"]["id"]

    def test_new_project_visit_appears_in_board_and_leads_once(self):
        rid = self.visit()
        board = self.builder.get("/api/builder/enquiries").json()
        self.assertIn(rid, [r["id"] for r in board["items"]])
        for _ in range(2):
            response = self.builder.get("/api/builder/leads")
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            found = [r for r in body["items"] if r.get("request_id") == rid]
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["project"], "Review Towers")
            self.assertEqual(found[0]["status"], "Site visit requested")
            self.assertEqual(found[0]["request_url"], f"/builder?request={rid}")
            self.assertFalse(found[0]["marketing_eligible"])
            self.assertEqual(body["metrics"]["workflow"], 1)
        self.assertEqual(self.other.get("/api/builder/leads").json()["items"], [])

    def test_confirmed_visit_updates_same_lead_and_metrics(self):
        rid = self.visit()
        response = self.builder.post(f"/api/builder/enquiries/{rid}/advance", headers=fixtures.HEADERS, json={})
        self.assertEqual(response.status_code, 200, response.text)
        body = self.builder.get("/api/builder/leads").json()
        self.assertEqual(body["items"][0]["status"], "Site visit scheduled")
        self.assertEqual(body["metrics"]["visits"], 1)
        self.assertEqual(body["metrics"]["workflow"], 1)
        self.assertTrue(body["items"][0]["history"])

    def test_same_company_sibling_cannot_see_another_accounts_request(self):
        rid = self.visit()
        with self.fixture.factory() as session:
            user = User(name="Sibling", email="sibling@request.test", role="builder", builder_id=1)
            session.add(user); session.commit()
            sibling = TestClient(self.buyer.app)
            sibling.cookies.set(COOKIE, auth.start_session(session,user,'request isolation test'))
            self.fixture.clients.append(sibling)
        self.assertEqual(sibling.get("/api/builder/leads").json()["items"], [])
        self.assertEqual(sibling.post(f"/api/builder/enquiries/{rid}/advance", headers=fixtures.HEADERS, json={}).status_code, 404)
