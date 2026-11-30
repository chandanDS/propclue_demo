"""Operational switches apply immediately, without publishing unreviewed content."""
import json
import unittest
from datetime import date, timedelta

from sqlalchemy import func, select

import enquiries
from api.models import ListingRevision
from pipelines.sources import portfolio
from tests import test_buyer_listing_overlay as fixtures

HEADERS = fixtures.HEADERS


class BuyerControlTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.BuyerListingOverlayTests()
        self.fixture.setUp()
        self.item = self.fixture.managed()
        self.builder, self.staff, self.buyer, self.other = self.fixture.fixture.clients

    def tearDown(self):
        self.fixture.tearDown()

    def data(self):
        rows = self.builder.get("/api/builder/listings").json()["items"]
        return next(i["data"] for i in rows if i["id"] == self.item["id"])

    def save(self, **changes):
        response = self.builder.put(f"/api/builder/listings/{self.item['id']}", json={"status": "Draft", "data": {**self.data(), **changes}}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def request(self, kind):
        return self.buyer.post("/api/listings/55/requests", json={"kind": kind, "name": "Buyer", "phone": "9876543210",
            "email": "buyer@gmail.com", "message": "Please share the floor plans.", "consent": True,
            "visit_date": (date.today() + timedelta(days=3)).isoformat(), "visit_slot": enquiries.SLOTS[0]}, headers=HEADERS)

    def test_flags_publish_immediately_while_content_stays_approved(self):
        saved = self.save(show_price=False, take_visits=False, take_enquiries=False, name="Private draft name")
        full = self.buyer.get("/api/listings/55").json()
        self.assertEqual(full["name"], self.fixture.data["name"])
        for key in ("show_price", "take_visits", "take_enquiries"):
            self.assertFalse(full[key])
        self.assertIsNone(full["price_min"])
        self.assertEqual(saved["review"]["status"], "draft")

    def test_switch_only_save_keeps_approved_content_approved(self):
        saved = self.save(take_visits=False)
        self.assertEqual(saved["review"]["status"], "approved")
        self.assertTrue(saved["review"]["live"])
        self.assertFalse(saved["data"]["take_visits"])

    def test_visits_and_enquiries_are_independent_and_checked_server_side(self):
        self.save(take_visits=False)
        self.assertEqual(self.request("visit").status_code, 403)
        enquiry = self.request("enquiry")
        self.assertEqual(enquiry.status_code, 200, enquiry.text)
        self.save(take_visits=True, take_enquiries=False)
        self.assertEqual(self.request("enquiry").status_code, 403)
        visit = self.request("visit")
        self.assertEqual(visit.status_code, 200, visit.text)

    def test_stale_open_form_cannot_create_a_request_after_switch_off(self):
        self.assertTrue(self.buyer.get("/api/listings/55").json()["take_visits"])
        self.save(take_visits=False, take_enquiries=False)
        for kind in ("visit", "enquiry"):
            response = self.request(kind)
            self.assertEqual(response.status_code, 403, response.text)
        with self.fixture.fixture.factory() as session:
            self.assertEqual(session.scalar(select(func.count(enquiries.CatalogEnquiry.id))), 0)

    def test_hidden_prices_are_redacted_from_every_surface_and_pipeline(self):
        self.save(show_price=False)
        full = self.buyer.get("/api/listings/55").json()
        search = self.buyer.get("/api/catalogue?q=current").json()["items"][0]
        marker = next(f["properties"] for f in self.buyer.get("/api/projects").json()["features"] if f["id"] == "listing-55")
        popup = self.buyer.get("/api/projects/listing-55").json()
        for result in (full, search, marker):
            self.assertFalse(result["show_price"])
            self.assertIsNone(result["price_min"])
            self.assertIsNone(result["price_max"])
            self.assertNotIn("Price from (₹ L)", result["unit_types"][0])
        self.assertNotIn("price", [f.get("key") for f in full["facts"]])
        self.assertFalse({"price_min", "price_max", "price_psf"} & {f["key"] for f in popup["fields"]})
        comparison = self.buyer.get("/api/compare/projects?ids=55,56").json()
        self.assertIn("Hidden by builder", json.dumps(comparison))
        self.assertNotIn("₹80", json.dumps(comparison, ensure_ascii=False))
        payload, _ = portfolio._fetch({})
        raw = json.loads(json.loads(payload)["rows"][0]["data_json"])
        self.assertFalse(raw["show_price"])
        self.assertNotIn("Price from (₹ L)", raw["units"][0])

    def test_old_review_approval_cannot_reenable_newer_controls(self):
        data = {**self.data(), "name": "Approved later"}
        pending = self.builder.put(f"/api/builder/listings/{self.item['id']}", json={"status": "Active", "data": data}, headers=HEADERS).json()
        saved = self.save(show_price=False, take_visits=False, take_enquiries=False)
        self.assertEqual(saved["review"]["status"], "pending")
        self.assertEqual(saved["review"]["revision_id"], pending["review"]["revision_id"])
        response = self.fixture.fixture.decision(pending["review"]["revision_id"])
        self.assertEqual(response.status_code, 200, response.text)
        full = self.buyer.get("/api/listings/55").json()
        self.assertEqual(full["name"], "Approved later")
        self.assertFalse(full["show_price"])
        self.assertEqual(self.request("visit").status_code, 403)
        self.assertEqual(self.request("enquiry").status_code, 403)

    def test_reenabling_shows_approved_prices_without_publishing_draft_prices(self):
        self.save(show_price=False, take_visits=False, units=[{"Configuration": "5 BHK", "Price from (₹ L)": 999}])
        self.save(show_price=True, take_visits=True)
        full = self.buyer.get("/api/listings/55").json()
        self.assertEqual(full["price_min"], 8_000_000)
        self.assertNotIn(999, [u.get("Price from (₹ L)") for u in full["unit_types"]])
        response = self.request("visit")
        self.assertEqual(response.status_code, 200, response.text)

    def test_other_builder_cannot_change_controls_and_missing_flags_keep_settings(self):
        self.save(show_price=False)
        denied = self.other.put(f"/api/builder/listings/{self.item['id']}", json={"status": "Draft", "data": {**self.data(), "show_price": True}}, headers=HEADERS)
        self.assertEqual(denied.status_code, 404)
        data = self.data()
        for key in ("show_price", "take_visits", "take_enquiries"): data.pop(key, None)
        response = self.builder.put(f"/api/builder/listings/{self.item['id']}", json={"status": "Draft", "data": data}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(self.buyer.get("/api/listings/55").json()["show_price"])
        bad = self.builder.put(f"/api/builder/listings/{self.item['id']}", json={"status": "Draft", "data": {**self.data(), "take_visits": "false"}}, headers=HEADERS)
        self.assertEqual(bad.status_code, 400)

    def test_catalogue_only_defaults_are_preserved(self):
        full = self.buyer.get("/api/listings/56").json()
        self.assertTrue(full["show_price"])
        self.assertTrue(full["take_visits"])
        self.assertTrue(full["take_enquiries"])
        self.assertIsNotNone(full["price_min"])


if __name__ == "__main__":
    unittest.main()
