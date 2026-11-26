"""Checks for the buyer endpoints (api/buyer.py) against the local PropClue catalogue.

    .venv/bin/python -m unittest tests.test_buyer_api

Skipped when the read-only catalogue Postgres is not reachable. Every row a test writes to the
app database belongs to a throwaway buyer, and is removed afterwards.
"""
from __future__ import annotations

import unittest
import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

import auth
import database
import enquiries
from api import buyer_data
from api.deps import COOKIE, ensure_tables
from api.main import app
from database import AreaComparison, ListingComparison, ListingFavourite, SavedArea, User
from search_history import RecentSearch

HEADERS = {"X-PropClue": "1"}


def _catalogue_ok() -> bool:
    try:
        return bool(buyer_data.catalogue()["items"])
    except Exception:
        return False


@unittest.skipUnless(_catalogue_ok(), "PropClue catalogue database not available")
class BuyerApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tables()
        cls.client = TestClient(app)
        cls.items = buyer_data.catalogue()["items"]
        with database.SessionLocal() as s:
            user = User(role="buyer", name="Test Buyer", email=f"buyer-api-{uuid.uuid4().hex[:10]}@example.invalid", city="Bengaluru")
            s.add(user)
            s.commit()
            cls.user_id = user.id
            cls.token = auth.start_session(s, user, "unittest")

    @classmethod
    def tearDownClass(cls):
        with database.SessionLocal() as s:
            uid = cls.user_id
            ids = s.scalars(select(enquiries.CatalogEnquiry.id).where(enquiries.CatalogEnquiry.buyer_id == uid)).all()
            if ids:
                s.execute(delete(enquiries.EnquiryEvent).where(enquiries.EnquiryEvent.enquiry_id.in_(ids)))
                s.execute(delete(enquiries.CatalogEnquiry).where(enquiries.CatalogEnquiry.id.in_(ids)))
            for model, column in ((enquiries.Notification, enquiries.Notification.user_id), (ListingFavourite, ListingFavourite.user_id),
                                  (RecentSearch, RecentSearch.user_id), (ListingComparison, ListingComparison.user_id),
                                  (AreaComparison, AreaComparison.user_id), (SavedArea, SavedArea.user_id),
                                  (auth.UserSession, auth.UserSession.user_id)):
                s.execute(delete(model).where(column == uid))
            s.execute(delete(User).where(User.id == uid))
            s.commit()

    def signed_in(self) -> TestClient:
        self.client.cookies.set(COOKIE, self.token)
        return self.client

    def signed_out(self) -> TestClient:
        self.client.cookies.clear()
        return self.client

    def test_catalogue_lists_cards_with_photos_and_labels(self):
        body = self.signed_out().get("/api/catalogue").json()
        self.assertEqual(len(body["items"]), body["total"])
        card = body["items"][0]
        for key in ("price_min", "status_label", "rera_registered", "sample_fields", "photos", "representative_photos", "pipeline_id"):
            self.assertIn(key, card)
        self.assertTrue(body["cities"])

    def test_filters_narrow_and_unpriced_can_be_left_out(self):
        city = self.items[0]["city_slug"]
        everything = self.signed_out().get(f"/api/catalogue?city={city}").json()
        self.assertTrue(all(i["city_slug"] == city for i in everything["items"]))
        cheap = self.client.get(f"/api/catalogue?city={city}&budget_max=10000000&include_unpriced=false").json()["items"]
        self.assertTrue(all((i["price_min"] or i["price_max"]) <= 10_000_000 for i in cheap))
        by_price = self.client.get("/api/catalogue?sort=price_low&include_unpriced=false").json()["items"]
        prices = [i["price_min"] or i["price_max"] for i in by_price]
        self.assertEqual(prices, sorted(prices))

    def test_possession_filter_keeps_homes_ready_by_that_year(self):
        body = self.signed_out().get("/api/catalogue").json()
        years = body["facets"]["possession"]
        if years:
            found = self.client.get(f"/api/catalogue?possession={years[0]}").json()["items"]
            for item in found:
                self.assertTrue(item["ready"] or int(item["possession"].split()[-1]) <= int(years[0]))
        ready = self.client.get("/api/catalogue?possession=ready").json()["items"]
        self.assertTrue(all(i["ready"] for i in ready))

    def test_pipeline_ids_follow_the_catalogue_rule(self):
        for item in self.items:
            if item["pipeline_id"]:
                self.assertEqual(item["pipeline_id"], f"listing-{item['id']}")

    def test_project_detail_keeps_sample_labels(self):
        item = next((i for i in self.items if i["sample_fields"]), self.items[0])
        body = self.signed_out().get(f"/api/listings/{item['id']}").json()
        labels = {f["label"]: f["sample"] for f in body["facts"]}
        self.assertIn("Price", labels)
        if "units" in item["sample_fields"]:
            self.assertTrue(labels["Units"])
        self.assertEqual(self.client.get("/api/listings/999999999").status_code, 404)

    def test_favourites_need_a_buyer_and_round_trip(self):
        lid = self.items[0]["id"]
        self.assertEqual(self.signed_out().put(f"/api/me/favourites/{lid}", headers=HEADERS).status_code, 401)
        client = self.signed_in()
        self.assertTrue(client.put(f"/api/me/favourites/{lid}", headers=HEADERS).json()["favourite"])
        self.assertTrue(client.get("/api/catalogue?favourites=true").json()["items"][0]["favourite"])
        saved = client.get("/api/me/saved").json()
        self.assertIn(lid, [f["listing_id"] for f in saved["favourites"]])
        client.delete(f"/api/me/favourites/{lid}", headers=HEADERS)
        self.assertEqual(client.get("/api/catalogue?favourites=true").json()["items"], [])

    def test_recent_searches_are_kept_per_city(self):
        client = self.signed_in()
        client.post("/api/me/searches", json={"query": "prestige", "city": "bangalore"}, headers=HEADERS)
        self.assertEqual(client.get("/api/me/searches?city=bangalore").json()["items"][0], "prestige")
        self.assertEqual(client.get("/api/me/searches?city=pune").json()["items"], [])

    def test_site_visit_is_checked_then_sent(self):
        client = self.signed_in()
        lid = self.items[0]["id"]
        bad = client.post(f"/api/listings/{lid}/requests", json={"kind": "visit", "name": "A", "phone": "123", "email": "a@b.co"}, headers=HEADERS)
        self.assertEqual(bad.status_code, 400)
        self.assertIn("10 digit", bad.json()["error"])
        ok = client.post(f"/api/listings/{lid}/requests", headers=HEADERS, json={
            "kind": "visit", "name": "Test Buyer", "phone": "98765 43210", "email": "buyer@example.invalid",
            "visit_date": (date.today() + timedelta(days=2)).isoformat(), "visit_slot": enquiries.SLOTS[0], "visitors": 2, "consent": True})
        self.assertEqual(ok.status_code, 200, ok.text)
        mine = client.get("/api/me/requests").json()["items"]
        self.assertEqual(mine[0]["status"], "Requested")
        self.assertTrue(mine[0]["events"])
        self.assertTrue(client.get(f"/api/listings/{lid}").json()["requests"])

    def test_compare_projects_marks_the_best_value(self):
        ids = ",".join(str(i["id"]) for i in self.items[:3])
        body = self.signed_out().get(f"/api/compare/projects?ids={ids}").json()
        self.assertEqual(len(body["projects"]), 3)
        marks = [c["mark"] for s in body["sections"] for r in s["rows"] for c in r["cells"]]
        self.assertIn("best", marks)

    def test_needs_score_pdf_and_save(self):
        payload = {"ids": [self.items[0]["id"], self.items[1]["id"]], "criteria": {"budget_cr": 2}}
        snapshot = self.signed_out().post("/api/compare/needs", json=payload, headers=HEADERS).json()
        self.assertEqual(len(snapshot["results"]), 2)
        for factor in snapshot["results"][0]["factors"]:
            self.assertFalse(factor["source"].startswith("Buyer-entered"))  # nobody typed these
        pdf = self.client.post("/api/compare/needs/pdf", json=payload, headers=HEADERS)
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertEqual(self.client.post("/api/me/comparisons", json=payload, headers=HEADERS).status_code, 401)
        client = self.signed_in()
        cid = client.post("/api/me/comparisons", json=payload, headers=HEADERS).json()["id"]
        self.assertIn(cid, [c["id"] for c in client.get("/api/me/saved").json()["project_comparisons"]])
        client.delete(f"/api/me/comparisons/{cid}", headers=HEADERS)

    def test_areas_compare_save_and_label_generated(self):
        areas = self.signed_out().get("/api/areas").json()["items"][:2]
        slugs = [a["slug"] for a in areas]
        body = self.client.get(f"/api/compare/areas?slugs={','.join(slugs)}").json()
        self.assertEqual([a["slug"] for a in body["areas"]], slugs)
        for head in body["areas"]:
            self.assertIn("generated", head)
        client = self.signed_in()
        self.assertEqual(client.post("/api/me/area-comparisons", json={"slugs": slugs}, headers=HEADERS).status_code, 200)
        client.put(f"/api/me/saved-areas/{slugs[0]}", headers=HEADERS)
        saved = client.get("/api/me/saved").json()
        self.assertEqual(saved["saved_areas"][0]["slug"], slugs[0])
        self.assertEqual(saved["area_comparisons"][0]["slugs"], slugs)

    def test_floorplan_page_is_served(self):
        page = self.signed_out().get("/api/floorplan")
        self.assertEqual(page.status_code, 200)
        self.assertIn("fp-shell", page.text)
        self.assertIn("run({parentElement", page.text)


if __name__ == "__main__":
    unittest.main()
