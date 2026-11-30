"""The same approved builder version must appear on every buyer surface."""
import copy
import json
import unittest
from unittest.mock import patch

import pandas as pd

from api import buyer_data
from api.models import ListingPublication
from portfolio_editor import PortfolioListing
from tests import test_listing_review as fixtures

HEADERS = fixtures.HEADERS


class BuyerListingOverlayTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ListingReviewTests()
        self.fixture.setUp()
        self.builder, self.staff, self.buyer, _ = self.fixture.clients
        areas, original, *_ = buyer_data._source_catalogue()
        frame = original.copy()
        frame["price_min"], frame["price_max"] = 1_000_000, 2_000_000
        frame["demo_details"] = [{"amenities": ["Old amenity"], "approved_banks": ["Old bank"], "configurations": ["1 BHK"]}]
        unclaimed = frame.assign(id=56, project_name="Unclaimed catalogue project", builder_name="No account company")
        frame = pd.concat([frame, unclaimed], ignore_index=True)
        self.base = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "id": f"listing-{i}", "geometry": {"type": "Point", "coordinates": [77, 13]},
             "properties": {"id": f"listing-{i}", "name": "Stale pipeline name", "price_min": 1, "price_max": 2, "builder": "Old label"}}
            for i in (55, 56, 999)]}
        points = {"listing-55": (13, 77), "listing-56": (13.1, 77.1)}
        self.patches = [patch.object(buyer_data, "_source_catalogue", return_value=(areas, frame, {}, points, {})),
                        patch("api.geo._projects", return_value=self.base),
                        patch("api.buyer_compare.source_data.load_area_highlights", return_value={})]
        for p in self.patches: p.start()
        self.data = {**self.fixture.data, "name": "Builder's current project", "units_total": 42,
                     "description": "A builder supplied description.", "maintenance": "₹4 per sq ft",
                     "amenities": ["Swimming pool", "Gym"], "banks": ["SBI", "HDFC Bank"],
                     "units": [{"Configuration": "2 BHK", "Carpet area (sq ft)": 900, "Price from (₹ L)": 80, "Units available": 0},
                               {"Configuration": "3 BHK", "Carpet area (sq ft)": 1200, "Price from (₹ L)": 120, "Units available": 8}]}

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.fixture.tearDown()

    def managed(self):
        item = self.fixture.create(linked=True)
        data = {**self.data, "documents": item["data"]["documents"]}
        response = self.builder.put(f"/api/builder/listings/{item['id']}", json={"status": "Active", "data": data}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.fixture.decision(response.json()["review"]["revision_id"]).status_code, 200)
        return response.json()

    def read(self, path):
        response = self.buyer.get(path)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_search_map_compare_and_pop_up_use_identical_builder_details(self):
        item = self.managed()
        search = self.read("/api/catalogue?q=current")["items"][0]
        full = self.read("/api/listings/55")
        marker = next(f["properties"] for f in self.read("/api/projects")["features"] if f["id"] == "listing-55")
        popup = self.read("/api/projects/listing-55")
        fields = {f["key"]: f["value"] for f in popup["fields"]}
        for result in (search, full, marker):
            self.assertEqual(result["name"], self.data["name"])
            self.assertEqual(result["price_min"], 8_000_000)
            self.assertEqual(result["price_max"], 12_000_000)
            self.assertEqual(result["units"], 42)
            self.assertEqual(result["unit_types"][0]["Units available"], 0)
            self.assertEqual(result["listing_source"], "builder")
        self.assertEqual(fields["amenities"], self.data["amenities"])
        self.assertEqual(fields["approved_banks"], self.data["banks"])
        self.assertEqual(full["banks"], self.data["banks"])
        self.assertEqual(full["details"]["maintenance_per_sqft"], "₹4 per sq ft")
        compare = self.read("/api/compare/projects?ids=55,56")
        texts = " ".join(c["text"] for section in compare["sections"] for row in section["rows"] for c in row["cells"])
        for text in ("SBI", "HDFC Bank", "Swimming pool", "900 sq ft", "0 available", "₹80"):
            self.assertIn(text, texts)
        self.assertEqual(compare["projects"][0]["listing_source"], "builder")
        self.assertEqual(self.base["features"][0]["properties"]["name"], "Stale pipeline name")

    def test_new_approval_updates_warm_readers_without_a_pipeline_run(self):
        item = self.managed()
        self.read("/api/projects")
        changed = {**item["data"], "name": "Updated after cache", "banks": [], "amenities": [],
                   "units": [{"Configuration": "4 BHK", "Price from (₹ L)": 150, "Units available": 2}]}
        response = self.builder.put(f"/api/builder/listings/{item['id']}", json={"status": "Active", "data": changed}, headers=HEADERS)
        self.assertEqual(self.read("/api/listings/55")["name"], self.data["name"])
        self.assertEqual(self.fixture.decision(response.json()["review"]["revision_id"]).status_code, 200)
        self.assertEqual(self.read("/api/listings/55")["banks"], [])
        self.assertEqual(self.read("/api/catalogue?q=cache")["items"][0]["price_min"], 15_000_000)
        self.assertEqual(next(f["properties"] for f in self.read("/api/projects")["features"] if f["id"] == "listing-55")["name"], "Updated after cache")
        self.assertEqual(self.read("/api/projects/listing-55")["name"], "Updated after cache")
        self.assertEqual(self.read("/api/compare/projects?ids=55")["projects"][0]["name"], "Updated after cache")

    def test_hidden_listing_is_absent_everywhere_even_with_stale_map_records(self):
        item = self.managed()
        response = self.builder.patch(f"/api/builder/listings/{item['id']}/live", json={"live": False}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn(55, [i["id"] for i in self.read("/api/catalogue")["items"]])
        self.assertNotIn("listing-55", [f["id"] for f in self.read("/api/projects")["features"]])
        self.assertEqual(self.buyer.get("/api/projects/listing-55").status_code, 404)
        self.assertEqual(self.buyer.get("/api/listings/55").status_code, 404)
        self.assertNotIn(55, [p["id"] for p in self.read("/api/compare/projects?ids=55,56")["projects"]])
        self.assertNotIn("listing-999", [f["id"] for f in self.read("/api/projects")["features"]])

    def test_catalogue_only_is_retained_with_explicit_provenance(self):
        full = self.read("/api/listings/56")
        self.assertEqual(full["listing_source"], "catalogue")
        self.assertFalse(full["builder_claimed"])
        self.assertIsNone(full["approved_at"])
        self.assertEqual(full["banks"], ["Old bank"])
        self.assertEqual(self.read("/api/projects/listing-56")["listing_source"], "catalogue")
        self.assertEqual(self.read("/api/compare/projects?ids=56")["projects"][0]["listing_source"], "catalogue")
        self.fixture.create(linked=True)  # Claimed, pending listing review: catalogue stays live.
        claimed = self.read("/api/listings/55")
        self.assertEqual(claimed["listing_source"], "catalogue")
        self.assertTrue(claimed["builder_claimed"])

    def test_builder_created_listing_appears_without_a_catalogue_or_pipeline_row(self):
        doc = self.fixture.upload()
        data = {**self.data, "name": "Brand new project", "latitude": 12.98, "longitude": 77.62, "city": "Bengaluru",
                "documents": {"RERA certificate": doc}}
        made = self.builder.post("/api/builder/listings", json={"status": "Active", "data": data}, headers=HEADERS)
        self.assertEqual(made.status_code, 200, made.text)
        item = made.json()
        lid, pid = -item["id"], f"listing-{-item['id']}"
        self.assertEqual(self.fixture.decision(item["review"]["revision_id"]).status_code, 200)
        self.assertEqual(self.read(f"/api/listings/{lid}")["name"], "Brand new project")
        marker = next(f for f in self.read("/api/projects")["features"] if f["id"] == pid)
        self.assertEqual(marker["geometry"]["coordinates"], [77.62, 12.98])
        self.assertEqual(self.read(f"/api/projects/{pid}")["name"], "Brand new project")
        self.assertEqual(self.read(f"/api/compare/projects?ids={lid}")["projects"][0]["id"], lid)
        self.assertEqual(self.read(f"/api/listings/{lid}/nearby")["state"], "unavailable")

    def test_hidden_prices_do_not_leak_through_units_map_or_compare(self):
        item = self.managed()
        changed = {**item["data"], "show_price": False}
        saved = self.builder.put(f"/api/builder/listings/{item['id']}", json={"status": "Active", "data": changed}, headers=HEADERS).json()
        self.assertEqual(self.fixture.decision(saved["review"]["revision_id"]).status_code, 200)
        full = self.read("/api/listings/55")
        self.assertIsNone(full["price_min"])
        self.assertNotIn("Price from (₹ L)", full["unit_types"][0])
        compare = self.read("/api/compare/projects?ids=55")
        self.assertNotIn("₹80", json.dumps(compare, ensure_ascii=False))
        self.assertIsNone(next(f["properties"] for f in self.read("/api/projects")["features"] if f["id"] == "listing-55")["price_min"])

    def test_coordinate_validation_and_no_invented_pin(self):
        for coords in ({"latitude": 12}, {"latitude": 95, "longitude": 77}, {"latitude": 12, "longitude": 181}):
            response = self.builder.post("/api/builder/listings", json={"data": {**self.data, **coords}}, headers=HEADERS)
            self.assertEqual(response.status_code, 400, response.text)
        item = self.fixture.create()
        self.fixture.decision(item["review"]["revision_id"])
        pid = f"listing-{-item['id']}"
        self.assertNotIn(pid, [f["id"] for f in self.read("/api/projects")["features"]])
        self.assertIn(-item["id"], [i["id"] for i in self.read("/api/catalogue")["items"]])

    def test_owned_inactive_t87_record_hides_its_catalogue_fallback(self):
        item = self.fixture.create(submit=False, linked=True)
        with self.fixture.factory() as session:
            state = session.get(ListingPublication, item["id"])
            if state is not None: session.delete(state)
            session.get(PortfolioListing, item["id"]).status = "Inactive"
            session.commit()
        self.assertEqual(self.buyer.get("/api/listings/55").status_code, 404)
        self.assertNotIn("listing-55", [f["id"] for f in self.read("/api/projects")["features"]])

    def test_approved_builder_data_remains_available_when_source_catalogue_is_down(self):
        self.managed()
        with patch.object(buyer_data, "_source_catalogue", side_effect=buyer_data.SourceUnavailable("offline")):
            full = self.read("/api/listings/55")
            self.assertEqual(full["name"], self.data["name"])
            self.assertEqual(full["banks"], self.data["banks"])
            self.assertEqual(self.read("/api/catalogue")["cities"][0]["slug"], "bangalore")
            self.assertEqual(self.read("/api/projects/listing-55")["name"], self.data["name"])


if __name__ == "__main__":
    unittest.main()
