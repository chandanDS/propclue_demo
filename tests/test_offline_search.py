"""The offline landing search must lead to a real locality detail and map centre."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from api import geo, deps
from api.main import app
from tests import test_listing_review as fixtures


class OfflineSearchTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ListingReviewTests(); self.fixture.setUp()
        self.mode = patch.dict("os.environ", {"PROPCLUE_DEMO_MODE": "1", "PROPCLUE_SOURCE_SNAPSHOT": "seed/propclue_catalogue.sql.gz", "PROPCLUE_DATA_DATABASE_URL": ""})
        self.mode.start(); geo.clear_caches()
        self.no_db = patch.object(geo, "_rows", side_effect=AssertionError("Offline map must not query Postgres")); self.no_db.start()
        self.client = self.fixture.buyer

    def tearDown(self):
        geo.clear_caches(); self.no_db.stop(); self.mode.stop(); self.fixture.tearDown()

    def test_area_suggestion_opens_matching_map_detail(self):
        reply = self.client.get("/api/search?q=whitef")
        self.assertEqual(reply.status_code, 200, reply.text)
        hit = next(h for h in reply.json() if h["id"] == "bangalore-whitefield")
        self.assertEqual(hit["kind"], "locality")
        self.assertEqual(hit["hint"], "Bengaluru")
        detail = self.client.get("/api/localities/" + hit["id"])
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["lat"], hit["lat"])
        self.assertEqual(detail.json()["lon"], hit["lon"])
        self.assertIsNone(detail.json()["boundary"])
        self.assertTrue(any(f["method"] == "generated" for f in detail.json()["fields"]))

    def test_city_alias_and_unknown_area(self):
        for query in ("Bengaluru", "Bangalore"):
            result = self.client.get("/api/search", params={"q": query})
            hit = next(h for h in result.json() if h["id"] == "catalogue-city-bangalore")
            self.assertEqual(self.client.get("/api/places/" + hit["id"]).status_code, 200)
        self.assertEqual(self.client.get("/api/search?q=doesnotexistxyz").json(), [])
        self.assertEqual(self.client.get("/api/localities/doesnotexistxyz").status_code, 404)

    def test_offline_map_layers_and_landing_counts_load(self):
        for path in ("/api/localities", "/api/locality-areas", "/api/projects", "/api/metro", "/api/metro-lines", "/api/places?level=ward", "/api/cities", "/api/coverage"):
            reply = self.client.get(path)
            self.assertEqual(reply.status_code, 200, f"{path}: {reply.text}")
        # The remaining catalogue areas have no usable coordinates; never invent map points.
        self.assertEqual(len(self.client.get("/api/localities").json()["features"]), 1482)
